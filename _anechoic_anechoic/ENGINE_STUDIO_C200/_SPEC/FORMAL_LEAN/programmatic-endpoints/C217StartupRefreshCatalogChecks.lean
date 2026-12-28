import OwnedSchemaSolution
import DraftC217StartupRefreshCompletion

open Anechoic.SchemaInstallation Anechoic.SchemaInstallation.Owned
open Anechoic.Programmatic.Endpoint
open Anechoic.C217.Stage1RetainedPublication

private def priorNames : List String := ["anechoic_loader.stg_atoms", "anechoic_loader.stg_ops_ingestion_issues_atoms",
  "anechoic_loader.stg_ops_load_attempts", "atom_processor.int_parsed_atoms", "atom_processor.int_parsed_atom_relations",
  "atom_processor.ops_parse_atom_issues", "canon.mrt_model", "canon.mrt_resolved_templates", "canon.mrt_project",
  "canon.mrt_components", "canon.mrt_endpoints", "canon.mrt_formal_spec", "canon.ops_canon_applied",
  "canon.ops_canon_attempts", "canon.ops_canon_compile_issues"]

private def others : List ObjectDefinition :=
  ((requiredObjects "C217").filter (· != startupReprojectionObject)).map fun object =>
    ⟨object, "existing declaration " ++ object.qualifiedName, "existing reflection " ++ object.qualifiedName⟩

-- The caller supplies the actual native reflection for a disposable fixture;
-- the only source of the proposed SQL is the C217 completion module.
private def fixture (reflection : String) : InstalledCatalog :=
  ⟨"stage-one", "review", others ++ [⟨startupReprojectionObject, startupRefreshDDL.sql, reflection⟩]⟩

#guard (stageOneStartupCatalog.map (·.qualifiedName)) == priorNames ++ ["atom_processor.ops_startup_reprojection"] &&
  !acceptsStageOneSchema (stageOneStartupCatalog.filter (· != startupReprojectionObject)) &&
  (atomPublicationCatalog.map (·.qualifiedName)) == ["atom_processor.mrt_atoms", "atom_processor.mrt_current_hashes"]
#guard let known := fixture "native reflection"
  (plan known "C217").toOption.any (fun statements => statements.length == 9 &&
    (statements.map (·.sql)).count startupRefreshDDL.sql == 1 &&
    statements.getLast?.any (fun step => (step.sql.splitOn "native reflection").length == 2)) &&
  (plan { known with definitions := others } "C217").isOk == false &&
  (plan { known with definitions := known.definitions ++ known.definitions.drop 3 } "C217").isOk == false
#guard startupRefreshDDL.parameters.isEmpty &&
  startupRefreshDDL.sql.startsWith ("CREATE TABLE " ++ startupReprojectionObject.qualifiedName ++ " (")

/-- Export the proposed DDL, or check one extracted carrier SQL block before
    adoption. This is a review fixture, not a schema installer. -/
def main : List String → IO Unit
  | [] => IO.println startupRefreshDDL.sql
  | [path] => do
    let carrierDDL ← IO.FS.readFile path
    unless carrierDDL.trimAscii.toString == startupRefreshDDL.sql do
      throw (IO.userError "C217 completion carrier does not match exact checked DDL")
  | _ => throw (IO.userError "Expected zero paths or one extracted C217 Table DDL block")
