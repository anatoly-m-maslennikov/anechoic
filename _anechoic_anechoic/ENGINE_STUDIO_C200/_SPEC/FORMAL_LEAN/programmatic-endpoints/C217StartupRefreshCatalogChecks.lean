import OwnedSchemaSolution

open Anechoic.SchemaInstallation Anechoic.SchemaInstallation.Owned
open Anechoic.Programmatic.Endpoint

private def others : List ObjectDefinition :=
  ((requiredObjects "C217").filter (· != projectionCommitObject)).map fun object =>
    ⟨object, "existing declaration " ++ object.qualifiedName, "existing reflection " ++ object.qualifiedName⟩

private def markerDDL : String := "CREATE TABLE atom_processor.ops_publication_commits (fixture VARCHAR)"

/-- This fixture checks roster and statement transport, not the carrier DDL.
    The release schema checks compile the actual AN-S-5931 SQL separately. -/
private def fixture (reflection : String) : InstalledCatalog :=
  ⟨"stage-one", "review", others ++ [⟨projectionCommitObject, markerDDL, reflection⟩]⟩

#guard stageOneStartupCatalog.contains projectionCommitObject &&
  !stageOneStartupCatalog.contains startupReprojectionObject &&
  !acceptsStageOneSchema (stageOneStartupCatalog.filter (· != projectionCommitObject)) &&
  (atomPublicationCatalog.map (·.qualifiedName)) == ["atom_processor.mrt_atoms", "atom_processor.mrt_current_hashes"]
#guard let known := fixture "native reflection"
  (plan known "C217").toOption.any (fun statements => statements.length == 9 &&
    (statements.map (·.sql)).count markerDDL == 1 &&
    statements.getLast?.any (fun step => (step.sql.splitOn "native reflection").length == 2)) &&
  (plan { known with definitions := others } "C217").isOk == false &&
  (plan { known with definitions := known.definitions ++ known.definitions.drop 3 } "C217").isOk == false
