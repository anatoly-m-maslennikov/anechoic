import LocalDatabase
import FormalActivationInputs

namespace Anechoic.Programmatic.StartupConfigReview

open Lean (Json)
open Anechoic.LocalDatabase (SqlStatement)

/-- The selected Canonical foreground, independently bound to the startup. -/
structure Selection where
  scope : RuntimeScope
  attempt : String
  generation : String
  startup : String
  database : String
  storage : String
  server : String
  model : String
  artifact : String

private def Selection.parameters (selected : Selection) : List Json :=
  [selected.attempt, selected.generation, selected.startup, selected.scope.project, selected.scope.runtime,
    selected.scope.instanceId, selected.database, selected.storage, selected.server, selected.model,
    selected.artifact, selected.attempt ++ "/stage"].map Json.str

/-- Existing C213 declaration selection, shared by startup discovery and its
    pre-write guard. The layout and Model operands come from admission. -/
def declaredConfigQuery (model layout : String) : SqlStatement :=
  ⟨r#"
WITH model AS (
  SELECT count(*) AS n, min(basis) AS basis, min(sha256(model::VARCHAR)) AS digest FROM canon.mrt_model
), declarations AS (
  SELECT "Header.Carrier.File.path" AS path, "Header.Revision.Ref ID" AS atom_ref,
         "Header.Directive.Template" AS template_id, "Header.Directive.Project Config.Viewpoint" AS viewpoint,
         "Content.Summary" AS summary, "Content.Meaning" AS meaning,
         "Content.Formal Declaration" AS formal_declaration
  FROM atom_processor.mrt_atoms
  WHERE "Header.Revision.status" = 'active'
    AND "Header.Directive.Project Config.Viewpoint" IS NOT NULL
)
SELECT CASE WHEN model.n = 1 AND model.basis = ? AND model.digest = model.basis
    AND NOT EXISTS (SELECT 1 FROM atom_processor.ops_parse_atom_issues)
    AND EXISTS (SELECT 1 FROM canon.mrt_resolved_templates WHERE basis = model.basis)
    AND NOT EXISTS (SELECT 1 FROM canon.mrt_resolved_templates WHERE basis <> model.basis)
    AND (SELECT sql FROM duckdb_tables() WHERE database_name = current_database()
         AND schema_name = 'atom_processor' AND table_name = 'mrt_atoms') = ?
    THEN coalesce((SELECT to_json(list(declarations ORDER BY path)) FROM declarations), '[]'::JSON)::VARCHAR
    ELSE error('C213 input does not match the settled C217 basis and layout') END AS roster,
  (SELECT sha256(to_json(list(to_json(t) ORDER BY id))::VARCHAR) FROM canon.mrt_resolved_templates t) AS templates
FROM model
"#, [.str model, .str layout]⟩

/-- Guard the exact source for discovery as well as settlement; no caller SQL. -/
def readStartupConfig (selection : Selection) (layout : String) : SqlStatement :=
  let query := declaredConfigQuery selection.model layout
  ⟨"WITH foreground AS (SELECT CASE WHEN count(*) = 1 THEN true " ++
    "ELSE error('C213 startup foreground does not match the selected generation') END AS exact " ++
    "FROM anechoic_loader.stg_ops_load_attempts WHERE status='done' AND retained " ++
    "AND attempt_id=? AND generation=? AND startup_id=? AND project_id=? AND runtime_id=? AND instance_id=? " ++
    "AND database_id=? AND storage_id=? AND server_instance=? AND model_sha256=? AND artifact_sha256=? " ++
    "AND stage_transaction_id=? AND generation_no=(SELECT max(generation_no) " ++
    "FROM anechoic_loader.stg_ops_load_attempts WHERE status='done')), captured AS (" ++ query.sql ++
    ") SELECT roster, templates FROM captured CROSS JOIN foreground WHERE exact",
    selection.parameters ++ query.parameters⟩

/-- Use the same guarded read during settlement, before replacing any Model
    rows. Hash/provenance changes alone do not request INT/MRT reprojection. -/
def guardStartupConfig (selection : Selection) (layout roster templates : String) : SqlStatement :=
  let query := readStartupConfig selection layout
  ⟨"WITH inputs AS (" ++ query.sql ++ ") SELECT CASE WHEN roster = ? AND templates = ? " ++
    "THEN true ELSE error('C213 startup declarations or Templates changed') END FROM inputs;",
    query.parameters ++ [.str roster, .str templates]⟩

end Anechoic.Programmatic.StartupConfigReview
