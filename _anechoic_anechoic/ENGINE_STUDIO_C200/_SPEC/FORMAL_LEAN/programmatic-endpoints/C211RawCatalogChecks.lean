import OwnedSchemaSolution

open Anechoic.Programmatic.Endpoint
open Anechoic.SchemaInstallation Anechoic.SchemaInstallation.Owned

#guard acceptsStageOneSchema stageOneStartupCatalog &&
  acceptsRawStageOneSchema rawStageOneStartupCatalog &&
  !acceptsRawStageOneSchema stageOneStartupCatalog &&
  !acceptsStageOneSchema rawStageOneStartupCatalog &&
  !acceptsRawStageOneSchema (rawStageOneStartupCatalog.filter (· != watcherCheckpointObject)) &&
  !acceptsRawStageOneSchema (rawStageOneStartupCatalog.filter (· != projectionCommitObject))

#guard (rawRequiredObjects "C211").map (·.qualifiedName) ==
  ["anechoic_loader.stg_atoms", "anechoic_loader.stg_ops_ingestion_issues_atoms",
   "anechoic_loader.stg_ops_load_attempts", "anechoic_loader.stg_watch_checkpoint"]
#guard (rawRequiredObjects "C217").map (·.qualifiedName) ==
  ["atom_processor.int_parsed_atoms", "atom_processor.int_parsed_atom_relations",
   "atom_processor.ops_parse_atom_issues", "atom_processor.ops_publication_commits"]
#guard rawRequiredObjects "C213" == requiredObjects "C213"
#guard (rawAnechoicStageFields.lookup "content") == some .text &&
  (anechoicStageFields.lookup "content") == some .json

private def fixture (objects : List DataObject) : InstalledCatalog :=
  ⟨"stage-one", "review", objects.map fun object =>
    ⟨object, "statement " ++ object.qualifiedName, "reflection " ++ object.qualifiedName⟩⟩

#guard (planFor .rawStartup (fixture (rawRequiredObjects "C217")) "C217").toOption.any
  (fun statements => statements.length == 9 &&
    (statements.map (·.sql)).count ("statement " ++ projectionCommitObject.qualifiedName) == 1)
#guard !(plan (fixture (rawRequiredObjects "C217")) "C217").isOk
#guard !(planFor .rawStartup (fixture (requiredObjects "C217")) "C217").isOk
#guard !(planFor .rawStartup (fixture (requiredObjects "C211")) "C211").isOk
