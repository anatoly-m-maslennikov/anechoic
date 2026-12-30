import ProjectionBodySql
import ProjectionContainmentSql
import ProjectionTemplateSql

namespace Anechoic.Model.ProjectionStage1Sql
open Lean Anechoic.LocalDatabase
open Anechoic.Model.ProjectionBodySql (firstStagedContentIssue firstRawStagedContentIssue mapRawSections)
open Anechoic.Model.ProjectionContainmentSql (normalizedContainmentReferences)
open Anechoic.Model.ProjectionTemplateSql (selectCurrentTemplates)

private def configRoles : Json := Json.mkObj <|
  (atom_role_names.filter (fun role => atom_role_family role == some .project_config)).map fun role =>
    (role_midfix role, toJson role)

/-- Produce one Stage 1 verdict per affected current-format carrier in the
    Specification/Project Config projection. The caller provides the checked
    retained roster and separately checks coverage before publication. This
    does not run the Stage 2 Header or Property instance validator. -/
def stagedVerdicts (affectedCarriers checkedRoster : SqlStatement) (additions : List AtomTemplate)
    (rawMarkdown : Bool := false) : SqlStatement :=
  let selected := selectCurrentTemplates ⟨"SELECT * FROM affected", []⟩ additions
  let valid := ⟨"SELECT * FROM eligible WHERE input_issue IS NULL", []⟩
  let sectionVerdicts := if rawMarkdown then firstRawStagedContentIssue valid else firstStagedContentIssue valid
  let sections := mapRawSections ⟨"SELECT e.path,e.content AS body FROM eligible e " ++
    "JOIN body_issues b USING(path) WHERE b.issue IS NULL", []⟩
  let derived := if rawMarkdown then ", derived_sections AS MATERIALIZED (" ++ sections.sql ++ ") " else " "
  let projected := if rawMarkdown then "d.content AS content" else "e.content"
  let joinDerived := if rawMarkdown then " LEFT JOIN derived_sections d USING(path)" else ""
  let refs := normalizedContainmentReferences ⟨"SELECT path,header FROM affected", []⟩
  ⟨"WITH affected AS MATERIALIZED (" ++ affectedCarriers.sql ++ "), roster AS MATERIALIZED (" ++ checkedRoster.sql ++ "), " ++
    "selected AS MATERIALIZED (" ++ selected.sql ++ "), owners AS MATERIALIZED (" ++ refs.sql ++ "), " ++
    "roles AS (SELECT ?::JSON AS ids), fields AS (SELECT s.*,o.owner_id, r.id AS matching_owner, " ++
    "CASE WHEN json_type(s.header,'$.atom_id')='VARCHAR' THEN json_extract_string(s.header,'$.atom_id') END AS id, " ++
    "json_extract(s.header,'$.state.version')::VARCHAR AS revision_text, " ++
    "CASE WHEN json_type(s.header,'$.state.status')='VARCHAR' THEN json_extract_string(s.header,'$.state.status') END AS status, ids " ++
    "FROM selected s LEFT JOIN owners o USING(path) LEFT JOIN roster r ON r.id=o.owner_id CROSS JOIN roles), " ++
    "typed AS (SELECT *,CASE WHEN regexp_full_match(revision_text,'[0-9]+') THEN try_cast(revision_text AS UBIGINT) END AS version, " ++
    "CASE WHEN family='SPEC' THEN 'Specification' WHEN family='PROJECT_CONFIG' THEN json_extract_string(ids,'/'||replace(replace(split_part(id,'-',2),'~','~0'),'/','~1')) END AS role FROM fields), " ++
    "eligible AS MATERIALIZED (SELECT *,CASE WHEN token IS NULL THEN template_issue WHEN owner_id IS NULL THEN 'Expected a Component container' " ++
    "WHEN matching_owner IS NULL THEN (CASE WHEN family='PROJECT_CONFIG' THEN 'Unresolved retained Project Config container ' " ++
    "ELSE 'Unresolved retained Project container ' END)||owner_id WHEN template_issue IS NOT NULL THEN template_issue " ++
    "WHEN coalesce(length(id),0)=0 THEN 'Expected an Atom ID for publication' " ++
    "WHEN version IS NULL OR version=0 THEN 'Expected a storable Atom revision version' " ++
    "WHEN coalesce(length(status),0)=0 THEN 'Expected an Atom revision status for publication' " ++
    "WHEN role IS NULL THEN 'Project Config identity has no declared Role' END AS input_issue FROM typed), " ++
    "body_issues AS MATERIALIZED (" ++ sectionVerdicts.sql ++ ")" ++ derived ++
    "SELECT e.path,e.filename,e.id,e.version,e.status,e.family,e.role,e.owner_id,e.template_id,e.header," ++
    projected ++ ", " ++
    "coalesce(e.input_issue,b.issue) AS message FROM eligible e LEFT JOIN body_issues b USING(path)" ++ joinDerived,
    affectedCarriers.parameters ++ checkedRoster.parameters ++ selected.parameters ++ [.str configRoles.compress]⟩

end Anechoic.Model.ProjectionStage1Sql
