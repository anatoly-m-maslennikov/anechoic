import LocalDatabaseTypes

namespace Anechoic.Model.ProjectionBodySql
open Anechoic.LocalDatabase

private def trimAscii (term : String) : String := "trim(" ++ term ++ ",' '||chr(9)||chr(10)||chr(13))"

/-- Reconstruct the Model's section body from a staged JSON section map.
    Summary and declared sections come first; all other headings follow in
    lexical order. Preserve unknown headings and their exact string values
    for the validator. Return shape errors as candidate issues, not SQL errors. -/
def reconstructBody (selected : SqlStatement) : SqlStatement :=
  ⟨"WITH body_input AS MATERIALIZED (SELECT path,content,['Summary']||from_json(sections,'[\"VARCHAR\"]') AS expected FROM (" ++ selected.sql ++
    ") picked), members AS MATERIALIZED (SELECT b.path,j.key AS heading,j.type AS kind,json_extract_string(j.value,'$') AS text " ++
    "FROM body_input b,json_each(b.content) j WHERE json_type(b.content)='OBJECT'), " ++
    "ordered AS (SELECT m.*,0 AS group_no,e.ord FROM body_input b,unnest(b.expected) WITH ORDINALITY e(name,ord) " ++
    "JOIN members m ON m.path=b.path AND m.heading=e.name UNION ALL SELECT m.*,1,0 FROM members m JOIN body_input b USING(path) " ++
    "WHERE NOT list_contains(b.expected,m.heading)), rendered AS (SELECT path, bool_and(kind='VARCHAR') AS strings, " ++
    "string_agg('## '||heading||chr(10)||chr(10)||text||chr(10)||chr(10),'' ORDER BY group_no,ord,heading) AS body FROM ordered GROUP BY path), " ++
    "checked AS (SELECT b.path,r.body,CASE WHEN json_type(b.content) IS DISTINCT FROM 'OBJECT' THEN 'object expected' " ++
    "WHEN NOT coalesce(r.strings,true) THEN 'String expected' END AS reconstruction_issue FROM body_input b LEFT JOIN rendered r USING(path)) " ++
    "SELECT path,CASE WHEN reconstruction_issue IS NULL THEN coalesce(body,'') END AS body,reconstruction_issue FROM checked",
    selected.parameters⟩

/-- Scan a Markdown body, keyed by unique path. H2 headings
    inside a fence are code. A fence closes only on the same marker, at least
    the opening width, with empty info. Keep line positions so later section
    checks can count occurrences and inspect prose or exact fenced payload. -/
def scanBody (bodies : SqlStatement) : SqlStatement :=
  ⟨"WITH RECURSIVE bodies AS MATERIALIZED (" ++ bodies.sql ++ "), " ++
    "lines AS (SELECT b.path,t.line_text,t.n,regexp_extract(t.line_text,'^ {0,3}(`{3,}|~{3,})(.*)$',1) AS fence_run," ++
    trimAscii "regexp_extract(t.line_text,'^ {0,3}(`{3,}|~{3,})(.*)$',2)" ++ " AS fence_info, " ++
    "CASE WHEN regexp_matches(t.line_text,'^ {0,3}##([ \\t]|$)') THEN " ++
    trimAscii "regexp_replace(t.line_text,'^ {0,3}##','')" ++ " END AS label FROM bodies b, " ++
    "unnest(string_split(b.body,chr(10))) WITH ORDINALITY t(line_text,n)), " ++
    "lexed AS MATERIALIZED (SELECT path,line_text,n, CASE WHEN length(fence_run)=0 OR " ++
    "(left(fence_run,1)='`' AND contains(fence_info,'`')) THEN NULL ELSE left(fence_run,1) END AS marker, " ++
    "length(fence_run) AS width,fence_info, " ++
    "CASE WHEN regexp_matches(regexp_replace(label,'#+$',''),'[ \\t]$') THEN " ++ trimAscii "regexp_replace(label,'#+$','')" ++
    " ELSE label END AS label FROM lines), " ++
    "scan(path,n,section_line,section_heading,marker,width,info,kind,event_info,line_text) AS (" ++
    "SELECT path,0::BIGINT,0::BIGINT,''::VARCHAR,NULL::VARCHAR,0::BIGINT,NULL::VARCHAR,''::VARCHAR,NULL::VARCHAR,''::VARCHAR FROM bodies UNION ALL " ++
    "SELECT l.path,l.n,CASE WHEN e.kind='heading' THEN l.n ELSE s.section_line END, " ++
    "CASE WHEN e.kind='heading' THEN l.label ELSE s.section_heading END, " ++
    "CASE e.kind WHEN 'open' THEN l.marker WHEN 'close' THEN NULL ELSE s.marker END, " ++
    "CASE e.kind WHEN 'open' THEN l.width WHEN 'close' THEN 0 ELSE s.width END, " ++
    "CASE e.kind WHEN 'open' THEN l.fence_info WHEN 'close' THEN NULL ELSE s.info END, " ++
    "e.kind,CASE e.kind WHEN 'open' THEN l.fence_info WHEN 'close' THEN s.info END,l.line_text " ++
    "FROM scan s JOIN lexed l ON l.path=s.path AND l.n=s.n+1 CROSS JOIN LATERAL (SELECT CASE " ++
    "WHEN s.marker IS NOT NULL THEN CASE WHEN l.marker=s.marker AND l.width>=s.width AND l.fence_info='' THEN 'close' ELSE 'code' END " ++
    "WHEN l.marker IS NOT NULL THEN 'open' WHEN l.label IS NOT NULL THEN 'heading' ELSE 'text' END AS kind) e) " ++
    "SELECT path,n AS line_no,section_line,section_heading,kind,event_info,line_text,marker IS NOT NULL AS fence_open FROM scan WHERE n<>0",
    bodies.parameters⟩

/-- First content diagnostic in Model order, or NULL for accepted content.
    Input: one body per selected path and the checked Template's fields
    `sections`, `section_alternatives`, `formal`, `endpoint`, `fence_tag`,
    `fence_name`, plus `is_draft`. This does not validate header/instance rules. -/
def firstContentIssue (selected : SqlStatement) : SqlStatement :=
  let scanned := scanBody ⟨"SELECT path,body FROM selected", []⟩
  ⟨"WITH selected AS MATERIALIZED (" ++ selected.sql ++ "), scanned AS MATERIALIZED (" ++ scanned.sql ++ "), " ++
    "ending AS (SELECT path,arg_max(fence_open,line_no) AS unterminated FROM scanned GROUP BY path), " ++
    "observed AS MATERIALIZED (SELECT path,section_line,section_heading, " ++
    "coalesce(list(event_info ORDER BY line_no) FILTER (WHERE kind='open'),[]::VARCHAR[]) AS fences, " ++
    "coalesce(bool_or(regexp_matches(line_text,'[A-Za-z0-9]')) FILTER (WHERE kind='text'),false) AS usable_summary, " ++
    "coalesce(bool_or(length(" ++ trimAscii "line_text" ++ ")>0) FILTER (WHERE kind='text'),false) AS prose, " ++
    "coalesce(bool_or(length(" ++ trimAscii "line_text" ++ ")>0) FILTER (WHERE kind='code'),false) AS code FROM scanned GROUP BY ALL), " ++
    "layout AS MATERIALIZED (SELECT s.*,a.headings IS NOT NULL AS alternate, " ++
    "['Summary'] || coalesce(a.headings,from_json(s.sections,'[\"VARCHAR\"]')) AS expected FROM selected s " ++
    "LEFT JOIN LATERAL (SELECT coalesce(list(section_heading) FILTER (WHERE section_line<>0 AND section_heading<>'Summary'),[]::VARCHAR[]) " ++
    "AS headings FROM observed o WHERE o.path=s.path) seen ON true " ++
    "LEFT JOIN LATERAL (SELECT from_json(value,'[\"VARCHAR\"]') AS headings FROM json_each(s.section_alternatives) j " ++
    "WHERE list_has_all(from_json(value,'[\"VARCHAR\"]'),seen.headings) AND list_has_all(seen.headings,from_json(value,'[\"VARCHAR\"]')) " ++
    "ORDER BY j.key::BIGINT LIMIT 1) a ON true), " ++
    "requirements AS (SELECT s.path,ord,name,is_draft,alternate,contains(expected,'Claim') AS has_claim, " ++
    "json_extract_string(formal,'/'||replace(replace(name,'~','~0'),'/','~1')||'/tag') AS tag, " ++
    "json_extract_string(formal,'/'||replace(replace(name,'~','~0'),'/','~1')||'/name') AS language " ++
    "FROM layout s, unnest(expected) WITH ORDINALITY e(name,ord)), " ++
    "evaluated AS (SELECT r.path,r.ord,r.name,CASE WHEN r.name='Summary' AND NOT r.is_draft AND NOT stats.summary " ++
    "THEN 'Summary is required for the filename' WHEN stats.n=0 AND r.name<>'Summary' THEN 'Missing section' " ++
    "WHEN stats.n>1 THEN 'Repeated section' WHEN (r.name='Claim' OR (r.alternate AND r.has_claim AND r.name='Details')) AND stats.bad_prose " ++
    "THEN 'Expected nonempty prose' WHEN starts_with(r.name,'Formal ') AND stats.bad_fence " ++
    "THEN 'Expected exactly one fenced '||r.language||' block' WHEN r.name='Formal Claim' AND stats.bad_claim " ++
    "THEN 'Expected a nonempty Lean block only' END AS issue FROM requirements r CROSS JOIN LATERAL " ++
    "(SELECT count(*) AS n,coalesce(bool_or(usable_summary),false) AS summary, " ++
    "bool_or(length(fences)>0 OR NOT prose) AS bad_prose, bool_or(fences IS DISTINCT FROM [r.tag]) AS bad_fence, " ++
    "bool_or(prose OR NOT code) AS bad_claim FROM observed o WHERE o.path=r.path AND o.section_heading=r.name AND o.section_line<>0) stats), " ++
    "issues AS (SELECT path,0 AS phase,0 AS ord,'Content: Unterminated code fence' AS issue FROM ending WHERE unterminated " ++
    "UNION ALL SELECT path,1,ord,name||': '||issue FROM evaluated WHERE issue IS NOT NULL " ++
    "UNION ALL SELECT o.path,2,o.section_line,o.section_heading||': Undeclared section' FROM observed o JOIN layout l USING(path) " ++
    "WHERE o.section_line<>0 AND NOT contains(l.expected,o.section_heading) UNION ALL " ++
    "SELECT o.path,3,o.section_line,coalesce(nullif(o.section_heading,''),'Content')||': Expected '||l.fence_name||' in every code fence' " ++
    "FROM observed o JOIN layout l USING(path) WHERE l.endpoint AND NOT starts_with(o.section_heading,'Formal ') " ++
    "AND EXISTS (SELECT 1 FROM unnest(o.fences) f(tag) WHERE f.tag<>l.fence_tag)) " ++
    "SELECT s.path,i.issue FROM selected s LEFT JOIN LATERAL (SELECT issue FROM issues i WHERE i.path=s.path ORDER BY phase,ord LIMIT 1) i ON true",
    selected.parameters⟩

/-- Build the derived projection section map, not the retained body. Pick the
    earliest value for each name so duplicate keys cannot break SQL. Validate
    the untouched Markdown independently before this map can publish. -/
def mapRawSections (bodies : SqlStatement) : SqlStatement :=
  let scanned := scanBody ⟨"SELECT path,body FROM raw_bodies", []⟩
  ⟨"WITH raw_bodies AS MATERIALIZED (" ++ bodies.sql ++ "), scanned AS MATERIALIZED (" ++ scanned.sql ++
    "), occurrences AS (SELECT path,section_heading,section_line, " ++
    trimAscii "coalesce(string_agg(line_text,chr(10) ORDER BY line_no) FILTER (WHERE kind<>'heading'),'')" ++
    " AS text FROM scanned WHERE section_line<>0 GROUP BY path,section_heading,section_line), " ++
    "preferred AS (SELECT path,section_heading,first(text ORDER BY section_line) AS text,count(*)>1 AS repeated FROM occurrences " ++
    "GROUP BY path,section_heading), grouped AS (SELECT path,json_group_object(section_heading,text) AS content, " ++
    "bool_or(repeated) AS repeated FROM preferred GROUP BY path), " ++
    "ending AS (SELECT path,arg_max(fence_open,line_no) AS unterminated FROM scanned GROUP BY path) " ++
    "SELECT b.path,coalesce(g.content,'{}'::JSON) AS content,coalesce(g.repeated,false) AS repeated, " ++
    "coalesce(e.unterminated,false) AS unterminated FROM raw_bodies b LEFT JOIN grouped g USING(path) LEFT JOIN ending e USING(path)",
    bodies.parameters⟩

private def draftAndLayout : String :=
  "(json_extract_string(s.header,'$.state.status') IS NOT DISTINCT FROM 'draft') AS is_draft, " ++
  "s.sections,s.section_alternatives,s.formal,s.endpoint,s.fence_tag,s.fence_name"

/-- Validate the exact staged Markdown directly. The model, not C211 or the
    derived section map, determines heading and fence violations. -/
def firstRawStagedContentIssue (selection : SqlStatement) : SqlStatement :=
  let content := firstContentIssue ⟨"SELECT s.path,s.content AS body," ++ draftAndLayout ++
    " FROM staged_selection s WHERE s.template_issue IS NULL", []⟩
  ⟨"WITH staged_selection AS MATERIALIZED (" ++ selection.sql ++ "), evaluated AS MATERIALIZED (" ++
    content.sql ++ ") SELECT s.path,coalesce(s.template_issue,e.issue) AS issue " ++
    "FROM staged_selection s LEFT JOIN evaluated e USING(path)", selection.parameters⟩

/-- Run Template and content issue routing over the legacy staged section map.
    Full Header/instance checks precede this phase for admitted carriers. -/
def firstStagedContentIssue (selection : SqlStatement) : SqlStatement :=
  let reconstructed := reconstructBody ⟨"SELECT path,content,sections FROM staged_selection WHERE template_issue IS NULL", []⟩
  let content := firstContentIssue ⟨"SELECT r.path,r.body," ++ draftAndLayout ++
    " FROM reconstructed r JOIN staged_selection s USING(path) " ++
    "WHERE r.reconstruction_issue IS NULL", []⟩
  ⟨"WITH staged_selection AS MATERIALIZED (" ++ selection.sql ++ "), reconstructed AS MATERIALIZED (" ++ reconstructed.sql ++
    "), evaluated AS MATERIALIZED (" ++ content.sql ++ ") SELECT s.path,coalesce(s.template_issue,r.reconstruction_issue,e.issue) AS issue " ++
    "FROM staged_selection s LEFT JOIN reconstructed r USING(path) LEFT JOIN evaluated e USING(path)", selection.parameters⟩

end Anechoic.Model.ProjectionBodySql
