import Stage1PublicationSql
import ProjectionStage1Sql
import ProjectionMaintenanceSql
import ProjectionBodySql

namespace Anechoic.C217.Stage1ProjectionPlan
open Lean Anechoic.Model Anechoic.AtomPublication Anechoic.LocalDatabase
open Anechoic.Model.ProjectionStage1Sql Anechoic.Model.ProjectionMaintenanceSql Anechoic.Model.ProjectionContainmentSql
open Anechoic.C217.Stage1PublicationSql

structure Basis where
  projectPath : Json
  attempt : Json
  generation : Json
  model : Json
  artifact : Json

/-- Typed artifact slots, not magic strings in otherwise literal SQL values. -/
def artifactBasis : Basis :=
  let bind := fun name => Json.mkObj [("bind", .str name)]
  ⟨bind "project_path", bind "attempt", bind "generation", bind "model", bind "artifact"⟩

private def retainedRoster (source : SqlStatement) (path : Json) : SqlStatement :=
  let root := decodedProjectRoot source path
  let components := componentRosterRows { source with sql :=
    "SELECT path,header,content FROM (" ++ source.sql ++ ") staged " ++
    "WHERE json_extract_string(header,'$.context.template')='component_declaration' AND json_extract_string(header,'$.state.status')='active'" }
  ⟨"SELECT * FROM (" ++ root.sql ++ ") p UNION ALL SELECT * FROM (" ++ components.sql ++ ") c", root.parameters ++ components.parameters⟩

private def temporary (name : String) (query : SqlStatement) : SqlStatement :=
  ⟨"CREATE TEMP TABLE " ++ name ++ " AS " ++ query.sql, query.parameters⟩

private def resultSlot (basis : Basis) : SqlStatement :=
  ⟨"SELECT a.attempt_id AS attempt,?::VARCHAR AS generation,?::VARCHAR AS model,?::VARCHAR AS artifact, " ++
    "true AS coverage_ok FROM anechoic_loader.stg_ops_load_attempts a WHERE a.attempt_id=? AND a.status='started' " ++
    "AND (SELECT count(*) FROM temp.main.c211_attempt_generation)=1",
    [basis.generation,basis.model,basis.artifact,basis.attempt]⟩

private def ticketOutcomes (carriers : SqlStatement) (rawMarkdown : Bool := false) : SqlStatement :=
  ⟨"SELECT path,filename,NULL::VARCHAR AS id,NULL::UBIGINT AS version,NULL::VARCHAR AS status,family,NULL::VARCHAR AS role, " ++
    "NULL::VARCHAR AS owner_id,NULL::VARCHAR AS template_id,header," ++
    (if rawMarkdown then "NULL::JSON AS content, " else "content, ") ++
    "CASE WHEN family='TKT' THEN 'Atom family: Ticket is outside this Project projection' " ++
    "WHEN family IS NULL THEN 'atom_family: Missing current Atom family' ELSE error('Unsupported staged Atom family') END AS message " ++
    "FROM (SELECT *,json_extract_string(header,'$.atom_family') AS family FROM (" ++ carriers.sql ++ ") captured) tagged " ++
    "WHERE family IS NULL OR family NOT IN ('SPEC','PROJECT_CONFIG')", carriers.parameters⟩

/-- Decode the same containment roster over the complete pinned startup snapshot. -/
def refreshRoster (retained : SqlStatement) (projectPath : Json) : SqlStatement :=
  retainedRoster retained projectPath

/-- Shared validation lowering. For startup refresh `carriers` is the full live
    snapshot, not the ordinary transaction's affected paths. -/
def refreshVerdicts (carriers roster : SqlStatement) (additions : List AtomTemplate)
    (rawMarkdown : Bool := false) : SqlStatement :=
  let selected : SqlStatement := ⟨"SELECT * FROM (" ++ carriers.sql ++ ") s WHERE json_extract_string(header,'$.atom_family') IN ('SPEC','PROJECT_CONFIG')", carriers.parameters⟩
  let admitted := stagedVerdicts selected roster additions rawMarkdown
  let other := ticketOutcomes carriers rawMarkdown
  ⟨"SELECT * FROM (" ++ admitted.sql ++ ") s UNION ALL SELECT * FROM (" ++ other.sql ++ ") o", admitted.parameters ++ other.parameters⟩

/-- The raw layout does not require a staged Project Declaration. The caller
    binds one validated roster row from C201's independently admitted basis. -/
def refreshRawRoster (retained admittedRoot : SqlStatement) : SqlStatement :=
  let candidates := "SELECT path,header,content FROM (" ++ retained.sql ++ ") staged " ++
    "WHERE json_extract_string(header,'$.context.template')='component_declaration' AND json_extract_string(header,'$.state.status')='active'"
  let mapped := Anechoic.Model.ProjectionBodySql.mapRawSections
    ⟨"SELECT path,content AS body FROM raw_component_candidates", []⟩
  let components := componentRosterRows ⟨"SELECT c.path,c.header,CASE WHEN m.repeated OR m.unterminated " ++
    "THEN error('Ambiguous retained Component sections') ELSE m.content END AS content FROM raw_component_candidates c " ++
    "JOIN mapped_component_sections m USING(path)", []⟩
  ⟨"WITH raw_component_candidates AS MATERIALIZED (" ++ candidates ++ "), mapped_component_sections AS MATERIALIZED (" ++
    mapped.sql ++ ") SELECT * FROM (" ++ admittedRoot.sql ++ ") root UNION ALL SELECT * FROM (" ++ components.sql ++ ") c",
    retained.parameters ++ admittedRoot.parameters⟩

/-- Compose the Stage 1 program against the C211 transaction-local generation.
    C217 checks/install its layout before this program is admitted. Every
    affected current candidate produces one verdict, kept locally until both
    the physical intermediates and MRT publish. The final slot acknowledges
    only this program; C211 still requires exact native commit settlement. -/
def checkedProgram (columns : List Schema.Column) (headings : List String) (additions : List AtomTemplate)
    (basis : Basis) : Except String (List SqlStatement) := do
  let current := stagedCarriers .current
  let previous := stagedCarriers .predecessor
  let roster : SqlStatement := ⟨"SELECT * FROM temp.main.c217_current_roster", []⟩
  let paths : SqlStatement := ⟨"SELECT path FROM temp.main.c217_affected_paths", []⟩
  let delta := affectedDeltaPaths
    (containmentEdges (retainedRoster previous basis.projectPath) (normalizedContainmentReferences previous))
    (containmentEdges roster (normalizedContainmentReferences current))
  let carriers : SqlStatement := ⟨"SELECT s.* FROM (" ++ current.sql ++ ") s JOIN temp.main.c217_affected_paths p USING(path)", current.parameters⟩
  let verdicts : SqlStatement := ⟨"SELECT * FROM temp.main.c217_stage1_verdicts", []⟩
  let outcomes : SqlStatement := ⟨"SELECT path,CASE WHEN family='TKT' THEN 'outside_projection' WHEN message IS NOT NULL THEN 'instance_invalid' END AS code,message FROM temp.main.c217_stage1_verdicts", []⟩
  let mrt ← publishMrt columns verdicts
  return [temporary "c217_current_roster" (retainedRoster current basis.projectPath),
    requireRootedRoster roster basis.projectPath "C00",
    temporary "c217_affected_paths" delta,
    removePriorProjection paths,
    temporary "c217_stage1_verdicts" (refreshVerdicts carriers roster additions),
    requireExactOutcomeCoverage ⟨"SELECT path FROM (" ++ carriers.sql ++ ") current_affected", carriers.parameters⟩ outcomes,
    publishIntermediate verdicts headings, mrt,
    ⟨"DROP TABLE temp.main.c217_stage1_verdicts", []⟩,
    ⟨"DROP TABLE temp.main.c217_affected_paths", []⟩,
    ⟨"DROP TABLE temp.main.c217_current_roster", []⟩,
    resultSlot basis]

def artifactPayload (columns : List Schema.Column) (templates : List ProjectionTemplate)
    (additions : List AtomTemplate) (view : String) : Except String Json := do
  let plan ← checkedProgram columns (templates.flatMap (·.column_headings) |>.eraseDups) additions artifactBasis
  return Json.mkObj [("layout", Json.mkObj [("definition",.str (Schema.create_table columns)),("view",.str view)]),
    ("statements",toJson (plan.map fun step => Json.mkObj [("sql",.str step.sql),("parameters",toJson step.parameters)]))]

end Anechoic.C217.Stage1ProjectionPlan
