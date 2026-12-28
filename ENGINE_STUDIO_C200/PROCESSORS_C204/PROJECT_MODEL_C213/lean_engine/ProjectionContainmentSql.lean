import LocalDatabaseTypes
import ProjectionJsonStringSql
import ProjectionJsonObjectSql

namespace Anechoic.Model.ProjectionContainmentSql
open Anechoic.LocalDatabase

/-- The decoded roster has `(path, id, parent)`; the admitted Project is
    the sole parentless row. Check forest shape against that exact carrier
    and identity before using the roster for containment resolution. -/
def requireRootedRoster (decodedRoster : SqlStatement) (projectPath : Lean.Json) (rootId : String) : SqlStatement :=
  ⟨"WITH RECURSIVE roster AS MATERIALIZED (" ++ decodedRoster.sql ++ "), " ++
    "wanted AS (SELECT ?::VARCHAR AS path, ?::VARCHAR AS id), " ++
    "reachable(id) AS (SELECT r.id FROM roster r, wanted w WHERE r.path=w.path AND r.id=w.id AND r.parent IS NULL " ++
    "UNION SELECT r.id FROM roster r JOIN reachable p ON r.parent=p.id), " ++
    "counts AS (SELECT count(*) AS total, count(DISTINCT path) AS paths, count(DISTINCT id) AS ids, " ++
    "count(*) FILTER (WHERE parent IS NULL) AS roots FROM roster) " ++
    "SELECT CASE WHEN roots<>1 OR total<>paths OR total<>ids OR total<>(SELECT count(*) FROM reachable) " ++
    "THEN error('Invalid retained Project or Component roster') ELSE true END AS rooted FROM counts",
    decodedRoster.parameters ++ [projectPath, .str rootId]⟩

/-- Read the IS_CONTAINED_BY input of rule-selected carriers after retained
    header normalization. The Model treats a Project Config's container as
    part of its `structure`, not the top-level Specification container.
    Missing or wrongly typed references remain for the verdict to diagnose. -/
def normalizedContainmentReferences (carriers : SqlStatement) : SqlStatement :=
  ⟨"WITH refs AS (SELECT path,CASE json_extract_string(header,'$.atom_family') " ++
    "WHEN 'SPEC' THEN json_extract(header,'$.container.component') " ++
    "WHEN 'PROJECT_CONFIG' THEN json_extract(header,'$.structure.container.component') END AS owner " ++
    "FROM (" ++ carriers.sql ++ ") normalized) " ++
    "SELECT path,json_extract_string(owner,'$') AS owner_id FROM refs WHERE json_type(owner)='VARCHAR'",
    carriers.parameters⟩

/-- Rule-selected containment references have `(path, owner_id)`.  Join them
    by resolved Component identity, never filename, Atom ID, Layer or Order.
    Missing owners have no edge here; the carrier validator must diagnose
    them separately against the same roster. Exclude the root's self-link. -/
def containmentEdges (checkedRoster containmentReferences : SqlStatement) : SqlStatement :=
  ⟨"WITH roster AS MATERIALIZED (" ++ checkedRoster.sql ++ "), refs AS MATERIALIZED (" ++ containmentReferences.sql ++
    ") SELECT owner.path AS prerequisite_path, refs.path AS dependent_path FROM refs " ++
    "JOIN roster owner ON refs.owner_id=owner.id WHERE owner.path<>refs.path",
    checkedRoster.parameters ++ containmentReferences.parameters⟩

private def identityFenceSql : String :=
  "opened AS (SELECT path, string_split(trim(json_extract_string(content, '/Formal Identity'), ' '||chr(9)||chr(13)||chr(10)), '```lean'||chr(10)) AS p FROM src), " ++
  "closed AS (SELECT path, CASE WHEN length(p)=2 AND p[1]='' THEN string_split(p[2], chr(10)||'```') " ++
  "ELSE error('Expected one Project identity fence') END AS p FROM opened), " ++
  "code AS (SELECT path, CASE WHEN length(p)=2 AND p[2]='' THEN p[1] " ++
  "ELSE error('Expected a closed Project identity fence') END AS text FROM closed), "

/-- Decode the fixed Project Identity envelope from the admitted carrier's
    staged content. Keep the two literal payloads as text so splitting does
    not imply that DuckDB's JSON parser and the Model parser agree. -/
def projectIdentityLiterals (stagedCarriers : SqlStatement) (projectPath : Lean.Json) : SqlStatement :=
  ⟨"WITH src AS MATERIALIZED (SELECT path,content FROM (" ++ stagedCarriers.sql ++ ") staged WHERE path=?), " ++
    identityFenceSql ++
    "decl AS (SELECT string_split(text, 'def projectIdentity : Lean.Json := json% ') AS p FROM code), " ++
    "payloads AS (SELECT CASE WHEN length(p)<>2 THEN error('Expected a literal Project identity') " ++
    "WHEN trim(p[1], ' '||chr(9)||chr(13)||chr(10))<>'import Lean'||chr(10)||chr(10)||'open Lean' THEN error('Unsupported Project identity preamble') " ++
    "ELSE string_split(p[2], chr(10)||chr(10)||'def projectStartupSettings : Lean.Json := json% ') END AS p FROM decl) " ++
    "SELECT CASE WHEN length(p)=2 THEN p[1] ELSE error('Expected one Project identity and startup settings') END AS identity_text, " ++
    "CASE WHEN length(p)=2 THEN p[2] ELSE error('Expected one Project identity and startup settings') END AS settings_text FROM payloads",
    stagedCarriers.parameters ++ [projectPath]⟩

open Anechoic.Model.ProjectionJsonObjectSql (normalizedObject objectStringMembers)

/-- Decode the admitted Project's parentless Identity for the roster.
    Startup settings must be an object; this step does not interpret them
    or replace the Project carrier validator. -/
def decodedProjectRoot (stagedCarriers : SqlStatement) (projectPath : Lean.Json) : SqlStatement :=
  let literals := projectIdentityLiterals ⟨"SELECT path,content FROM selected", []⟩ projectPath
  ⟨"WITH selected AS MATERIALIZED (SELECT path,header,content FROM (" ++ stagedCarriers.sql ++ ") staged WHERE path=?), " ++
    "literals AS MATERIALIZED (" ++ literals.sql ++ ") " ++
    "SELECT h.path,CASE WHEN entries.extra<>0 THEN error('Project identity must not declare a parent or other fields') " ++
    "WHEN coalesce(length(trim(entries.name,' '||chr(9)||chr(13)||chr(10))),0)=0 THEN error('Project identity has no name') " ++
    "WHEN entries.id IS DISTINCT FROM 'C00' OR json_extract_string(h.header,'$.container.component') IS DISTINCT FROM entries.id " ++
    "THEN error('Project Identity differs from root container') " ++
    "WHEN length(" ++ normalizedObject "literals.settings_text" ++ ")>0 THEN entries.id ELSE error('Expected Project startup settings') END AS id, " ++
    "NULL::VARCHAR AS parent FROM selected h CROSS JOIN literals CROSS JOIN LATERAL (SELECT " ++
    "count(*) FILTER (WHERE field NOT IN ('id','name')) AS extra, " ++
    "max(string_value) FILTER (WHERE field='name') AS name,max(string_value) FILTER (WHERE field='id') AS id FROM (" ++
    objectStringMembers "literals.identity_text" ++ ") members) entries",
    stagedCarriers.parameters ++ [projectPath] ++ literals.parameters⟩

/-- Take only the already-selected Active Component carriers. Split either
    admitted Identity form without interpreting its payload or its Endpoint
    roster. Preserve the authored fields verbatim, including Order and Layer. -/
def componentIdentityParts (selectedComponents : SqlStatement) : SqlStatement :=
  ⟨"WITH src AS MATERIALIZED (" ++ selectedComponents.sql ++ "), " ++ identityFenceSql ++
    "decl AS (SELECT path, starts_with(text, 'import Lean'||chr(10)) AS literal, " ++
    "string_split(text, CASE WHEN starts_with(text, 'import Lean'||chr(10)) THEN 'def componentIdentity : Lean.Json := json% ' " ++
    "ELSE 'def componentIdentity : AuthoredComponentIdentity where'||chr(10) END) AS p FROM code), " ++
    "parts AS (SELECT path, literal, CASE WHEN length(p)=2 THEN trim(p[1], ' '||chr(9)||chr(13)||chr(10)) " ++
    "WHEN literal THEN error('Expected literal Component identity') ELSE error('Expected an authored Component identity') END AS preamble, " ++
    "string_split(p[2], chr(10)||CASE WHEN literal THEN chr(10)||'def componentPlacement : Lean.Json := json% ' " ++
    "ELSE 'def direct_endpoints : List (String × EndpointIdentity) :='||chr(10) END) AS body FROM decl) " ++
    "SELECT path, literal, preamble, CASE WHEN (literal AND length(body)=2) OR (NOT literal AND length(body) BETWEEN 1 AND 2) THEN body[1] " ++
    "WHEN literal THEN error('Expected Component identity and placement literals') ELSE error('Expected at most one direct Endpoint roster') END AS identity_text, " ++
    "body[2] AS secondary_text FROM parts", selectedComponents.parameters⟩

open Anechoic.Model.ProjectionJsonStringSql (stringSyntax stringListSyntax decodeString)

/-- Check AuthoredComponentIdentity syntax and lift the three JSON string
    payloads as text, leaving decoding to the checked JSON value lowering.
    The whitelist is validated as a list of Strings, not used for containment. -/
def authoredComponentFields (parts : SqlStatement) : SqlStatement :=
  ⟨"WITH authored AS MATERIALIZED (SELECT path,preamble,secondary_text,string_split(identity_text,chr(10)) AS l FROM (" ++ parts.sql ++
    ") p WHERE NOT literal), " ++
    "checked AS (SELECT path,l,CASE WHEN preamble<>('import StudioComponentIdentity'||chr(10)||chr(10)||'open Anechoic.Programmatic'|| " ++
    "CASE WHEN secondary_text IS NULL THEN '' ELSE chr(10)||'open Anechoic.Programmatic.Endpoint (EndpointIdentity)' END) THEN " ++
    "CASE WHEN secondary_text IS NULL THEN error('Unsupported Component identity preamble') ELSE error('Unsupported Component roster preamble') END " ++
    "WHEN secondary_text IS NOT NULL AND NOT regexp_full_match(trim(secondary_text,' '||chr(9)||chr(13)||chr(10)), '\\[([\\s\\S]*)\\]') " ++
    "THEN error('Expected a separate literal direct Endpoint roster') WHEN length(l)<6 THEN error('Unsupported Component identity layout') " ++
    "WHEN length(l) NOT IN (6,8) THEN error('Unsupported Component parameter layout') " ++
    "WHEN length(l)=8 AND NOT regexp_full_match(l[7], '  order_number := some -?[0-9]+') THEN error('Expected a literal Component Order number') " ++
    "WHEN length(l)=8 AND l[8] NOT IN ('  execution := some \"In-Process\"','  execution := some \"Process\"','  execution := some \"Multi-Process\"') " ++
    "THEN error('Expected a literal Component Execution mode') WHEN l[4] NOT IN ('  ordered := true','  ordered := false') " ++
    "THEN error('Unsupported Component ordering') WHEN l[5]<>'  layer := none' AND NOT regexp_full_match(l[5], '  layer := some [0-9]+') " ++
    "THEN error('Unsupported Component layer') WHEN NOT starts_with(l[6],'  viewpoint_whitelist := ') " ++
    "THEN error('Expected Component viewpoint whitelist') WHEN NOT regexp_full_match(substr(l[6],26), '" ++ stringListSyntax ++ "') " ++
    "THEN error('Expected Component viewpoint whitelist as a JSON string list') ELSE true END AS valid FROM authored), " ++
    "fields AS (SELECT path,valid,regexp_extract(l[1], '^  component_id := (.*)$',1) AS id, " ++
    "regexp_extract(l[2], '^  parent := (.*)$',1) AS parent, regexp_extract(l[3], '^  name := (.*)$',1) AS name FROM checked) " ++
    "SELECT path,CASE WHEN valid AND regexp_full_match(trim(id,' '||chr(9)||chr(13)), '" ++ stringSyntax ++ "') THEN id " ++
    "ELSE error('Expected Component Identity field component_id') END AS id_text, " ++
    "CASE WHEN valid AND regexp_full_match(trim(parent,' '||chr(9)||chr(13)), '" ++ stringSyntax ++ "') THEN parent " ++
    "ELSE error('Expected Component Identity field parent') END AS parent_text, " ++
    "CASE WHEN valid AND regexp_full_match(trim(name,' '||chr(9)||chr(13)), '" ++ stringSyntax ++ "') THEN name " ++
    "ELSE error('Expected Component Identity field name') END AS name_text FROM fields", parts.parameters⟩

/-- Lower the three checked string fields without changing their authored
    Unicode value. This reads only AuthoredComponentIdentity rows. -/
def decodedAuthoredComponents (parts : SqlStatement) : SqlStatement :=
  let fields := authoredComponentFields parts
  ⟨"SELECT path," ++ decodeString "id_text" ++ " AS id," ++ decodeString "parent_text" ++ " AS parent," ++
    decodeString "name_text" ++ " AS name FROM (" ++ fields.sql ++ ") fields", fields.parameters⟩

/-- Lower Component identity/placement literals. The placement payload must
    be an object; C217 does not interpret it or substitute it for Identity. -/
def decodedLiteralComponents (parts : SqlStatement) : SqlStatement :=
  ⟨"WITH literals AS MATERIALIZED (SELECT path,preamble,identity_text,secondary_text FROM (" ++ parts.sql ++ ") p WHERE literal) " ++
    "SELECT literals.path,CASE WHEN preamble<>('import Lean'||chr(10)||chr(10)||'open Lean') " ++
    "THEN error('Unsupported Component identity preamble') WHEN entries.extra<>0 THEN error('Unexpected Component Identity field') " ++
    "WHEN length(" ++ normalizedObject "literals.secondary_text" ++ ")>0 THEN entries.id " ++
    "ELSE error('Expected Component placement object') END AS id,entries.parent,entries.name FROM literals " ++
    "CROSS JOIN LATERAL (SELECT count(*) FILTER (WHERE field NOT IN ('id','parent','name','parameters')) AS extra, " ++
    "max(string_value) FILTER (WHERE field='id') AS id,max(string_value) FILTER (WHERE field='parent') AS parent, " ++
    "max(string_value) FILTER (WHERE field='name') AS name FROM (" ++ objectStringMembers "literals.identity_text" ++ ") members) entries",
    parts.parameters⟩

/-- Normalize the already-selected Active Component carriers into roster rows.
    Verify the declared ID and compare the parent to carrier containment. The
    full Model validator still checks the surrounding carrier and sections. -/
def componentRosterRows (selectedComponents : SqlStatement) : SqlStatement :=
  let parts := componentIdentityParts ⟨"SELECT path,content FROM selected", []⟩
  let shared := ⟨"SELECT * FROM parts", []⟩
  let authored := decodedAuthoredComponents shared
  let literal := decodedLiteralComponents shared
  ⟨"WITH selected AS MATERIALIZED (" ++ selectedComponents.sql ++ "), parts AS MATERIALIZED (" ++ parts.sql ++ "), " ++
    "owners AS MATERIALIZED (SELECT * FROM (" ++ authored.sql ++ ") authored UNION ALL SELECT * FROM (" ++ literal.sql ++ ") literal) " ++
    "SELECT o.path,CASE WHEN NOT coalesce(regexp_full_match(o.id,'C[0-9]+'),false) OR " ++
    "coalesce(length(trim(o.name,' '||chr(9)||chr(10)||chr(13))),0)=0 THEN error('Invalid retained Component identity') " ++
    "WHEN o.parent IS NULL OR o.parent IS DISTINCT FROM json_extract_string(s.header,'$.container.component') " ++
    "THEN error('Component parent differs from carrier containment') ELSE o.id END AS id,o.parent " ++
    "FROM owners o JOIN selected s ON s.path=o.path", selectedComponents.parameters⟩

end Anechoic.Model.ProjectionContainmentSql
