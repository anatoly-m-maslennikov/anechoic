import AtomSectionProjection

namespace Anechoic.C217.Stage1PublicationSql
open Lean Anechoic.AtomPublication Anechoic.LocalDatabase Anechoic.Model

private def hashSectionMap (currentHeadings : List String) : Json :=
  sections_for_hashes (Json.mkObj (currentHeadings.map fun heading => (heading, .str heading)))

/-- Persist checked Stage 1 verdicts to the owner tables. The caller checks
    exact affected-path coverage and removes prior results in the same
    transaction. The emitted statement does not grant Ready or settle alone. -/
def publishIntermediate (verdicts : SqlStatement) (currentHeadings : List String) : SqlStatement :=
  ⟨"WITH verdicts AS MATERIALIZED (" ++ verdicts.sql ++ "), " ++
    "formal_map AS MATERIALIZED (SELECT key,json_extract_string(value,'$') AS heading FROM json_each(?::JSON)), " ++
    "valid AS MATERIALIZED (SELECT v.*,sections.hash_fields FROM verdicts v CROSS JOIN LATERAL (" ++
    "SELECT coalesce(json_group_object(f.key,j.value),'{}'::JSON) AS hash_fields FROM json_each(v.content) j " ++
    "JOIN formal_map f ON j.key=f.heading) sections WHERE v.message IS NULL), " ++
    "accepted AS MATERIALIZED (INSERT INTO atom_processor.int_parsed_atoms (id,version,path,formal_sections,relations) " ++
    "SELECT id,version,path,hash_fields,json_object('IS_CONTAINED_BY',owner_id) FROM valid RETURNING id,version,path), " ++
    "edges AS MATERIALIZED (INSERT INTO atom_processor.int_parsed_atom_relations (source,source_version,relation,target) " ++
    "SELECT a.id,a.version,'IS_CONTAINED_BY',v.owner_id FROM accepted a JOIN valid v USING(id,version,path) RETURNING source,source_version), " ++
    "rejected AS MATERIALIZED (INSERT INTO atom_processor.ops_parse_atom_issues (path,id,version,code,message) " ++
    "SELECT path,NULL,NULL,'instance_invalid',message FROM verdicts WHERE message IS NOT NULL AND family IS DISTINCT FROM 'TKT' RETURNING path), " ++
    "summary AS (SELECT (SELECT count(*) FROM accepted) AS atoms,(SELECT count(*) FROM edges) AS relations," ++
    "(SELECT count(*) FROM rejected) AS issues,(SELECT count(*) FROM verdicts WHERE family='TKT' AND message IS NOT NULL) AS outside_projection," ++
    "(SELECT count(*) FROM verdicts) AS candidates,(SELECT count(*) FROM valid) AS eligible) " ++
    "SELECT CASE WHEN atoms=eligible AND atoms=relations AND atoms+issues+outside_projection=candidates THEN true " ++
    "ELSE error('Incomplete C217 intermediate publication') END AS published, atoms,relations,issues FROM summary",
    verdicts.parameters ++ [.str (hashSectionMap currentHeadings).compress]⟩

private def sqlText (text : String) : String := "'" ++ text.replace "'" "''" ++ "'"

private def sqlName (name : String) : String := "\"" ++ name.replace "\"" "\"\"" ++ "\""

private def contentValue (name : String) : String :=
  "json_extract_string(v.content," ++ sqlText ("/" ++ (name.replace "~" "~0").replace "/" "~1") ++ ")"

private def mrtValue (column : Schema.Column) : Option String :=
  match column.path with
  | ["Content", name] => some (contentValue name)
  | ["Header", "Carrier", "File", "Name"] => some "v.filename"
  | ["Header", "Carrier", "File", "Path"] => some "a.path"
  | ["Header", "Identity", "Node kind"] => some (sqlText atom.ref.name)
  | ["Header", "Identity", "Role"] => some "v.role"
  | ["Header", "Identity", "ID"] => some "a.id"
  | ["Header", "Revision", "version"] => some "a.version"
  | ["Header", "Revision", "status"] => some "v.status"
  | ["Header", "Revision", "Ref ID"] => some
      "a.id||'@'||a.version::VARCHAR||CASE WHEN list_contains(CASE WHEN v.family='PROJECT_CONFIG' THEN editing.config ELSE editing.spec END,v.status) THEN '-draft' ELSE '' END"
  | ["Header", "Revision", "updated_at"] => some "json_extract_string(v.header,'$.state.updated_at')"
  | ["Header", "Directive", "Template"] => some "v.template_id"
  | ["Header", "Directive", "Specification", "Tier"] => some
      "CASE WHEN v.family='SPEC' THEN json_extract_string(v.header,'$.tier')::BIGNUM END"
  | ["Header", "Directive", "Specification", "Viewpoint"] => some
      "CASE WHEN v.family='SPEC' THEN json_extract_string(v.header,'$.context.viewpoint') END"
  | ["Header", "Directive", "Project Config", "Viewpoint"] => some
      "CASE WHEN v.family='PROJECT_CONFIG' THEN json_extract_string(v.header,'$.context.viewpoint') END"
  | ["Header", "Relations", "IS_CONTAINED_BY"] => some "e.target"
  | ["Header", "Concern", "Path"] => some "json_extract_string(v.header,'$.concern.path')"
  | ["Header", "Concern", "Relation"] => some "json_extract_string(v.header,'$.concern.relation')"
  | ["Header", "Concern", "Subject"] => some "json_extract_string(v.header,'$.concern.subject')"
  | _ => none

/-- Publish the materialized results from the same checked native batch.
    Use the compiled MRT column layout, and require every accepted Atom's
    stored revision and containment Relation before making it visible. -/
def publishMrt (columns : List Schema.Column) (verdicts : SqlStatement) : Except String SqlStatement := do
  let mapped := columns.filterMap fun column => (mrtValue column).map (column, ·)
  unless Schema.revision_key.all (fun path => mapped.any (fun entry => entry.1.path == path)) do
    throw "Missing MRT revision key in checked Stage 1 layout"
  let names := String.intercalate "," (mapped.map (sqlName ∘ Schema.column_name ∘ (·.1.path)))
  let values := String.intercalate "," (mapped.map fun (column, value) => "(" ++ value ++ ")::" ++ Schema.column_type column)
  return ⟨"WITH verdicts AS MATERIALIZED (" ++ verdicts.sql ++ "), " ++
    "editing AS (SELECT from_json(?::JSON,'[\"VARCHAR\"]') AS spec,from_json(?::JSON,'[\"VARCHAR\"]') AS config), " ++
    "published AS MATERIALIZED (INSERT INTO atom_processor.mrt_atoms (" ++ names ++ ") SELECT " ++ values ++
    " FROM verdicts v JOIN atom_processor.int_parsed_atoms a ON (a.id,a.version,a.path)=(v.id,v.version,v.path) " ++
    "JOIN atom_processor.int_parsed_atom_relations e ON (e.source,e.source_version)=(a.id,a.version) " ++
    "AND e.relation='IS_CONTAINED_BY' AND e.target=v.owner_id CROSS JOIN editing WHERE v.message IS NULL " ++
    "RETURNING 1), counts AS (SELECT (SELECT count(*) FROM published) AS actual,(SELECT count(*) FROM verdicts WHERE message IS NULL) AS expected) " ++
    "SELECT CASE WHEN actual=expected THEN true ELSE error('Incomplete C217 MRT publication') END AS published,actual FROM counts",
    verdicts.parameters ++ [.str (toJson (atom_statuses_in_group .spec .editing)).compress,
      .str (toJson (atom_statuses_in_group .project_config .editing)).compress]⟩

end Anechoic.C217.Stage1PublicationSql
