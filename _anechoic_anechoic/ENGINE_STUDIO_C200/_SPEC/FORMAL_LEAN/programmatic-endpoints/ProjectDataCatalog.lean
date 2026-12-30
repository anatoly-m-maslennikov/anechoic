import StudioShapes

namespace Anechoic.Programmatic.Endpoint

inductive SchemaOwner where
  | anechoicLoader | implementationLoader | atomProcessor | canon | realizationProcessor | iwe
  deriving DecidableEq, Repr

def SchemaOwner.schema : SchemaOwner → String
  | .anechoicLoader => "anechoic_loader"
  | .implementationLoader => "implementation_loader"
  | .atomProcessor => "atom_processor"
  | .canon => "canon"
  | .realizationProcessor => "realization_processor"
  | .iwe => "iwe"

structure DataObject where
  owner : SchemaOwner
  name : String
  isView : Bool := false
  deriving DecidableEq, Repr

def DataObject.qualifiedName (object : DataObject) : String :=
  object.owner.schema ++ "." ++ object.name

def startupReprojectionObject : DataObject := ⟨.atomProcessor, "ops_startup_reprojection", false⟩
def projectionCommitObject : DataObject := ⟨.atomProcessor, "ops_publication_commits", false⟩

def dataCatalog : List DataObject :=
  [(SchemaOwner.anechoicLoader, ["stg_atoms", "stg_ops_ingestion_issues_atoms", "stg_ops_load_attempts", "stg_watch_checkpoint"]),
   (.implementationLoader, ["stg_realization", "stg_ops_ingestion_issues_realization"]),
   (.atomProcessor, ["int_parsed_atoms", "int_parsed_atom_relations", "ops_parse_atom_issues", "mrt_atoms"]),
   (.canon, ["mrt_model", "mrt_resolved_templates", "mrt_project", "mrt_components", "mrt_endpoints",
     "mrt_formal_spec", "ops_canon_applied", "ops_canon_attempts", "ops_canon_compile_issues"]),
   (.realizationProcessor, ["int_realization_nodes", "int_realization_edges", "int_realization_import_sites",
     "int_realization_import_occurrences", "int_realization_call_sites", "int_realization_call_occurrences",
     "mrt_realization"]),
   (.iwe, ["bookmarks"])].flatMap (fun (owner, names) => names.map fun name => ⟨owner, name, false⟩) ++
    [⟨.atomProcessor, "mrt_current_hashes", true⟩, projectionCommitObject]

def stageOneDataCatalog : List DataObject :=
  dataCatalog.filter fun object =>
    [SchemaOwner.anechoicLoader, .atomProcessor, .canon].contains object.owner

#guard stageOneDataCatalog.length == 19 &&
  (stageOneDataCatalog.filter (·.isView)).map DataObject.qualifiedName == ["atom_processor.mrt_current_hashes"]

def atomPublicationCatalog : List DataObject :=
  [⟨.atomProcessor, "mrt_atoms", false⟩, ⟨.atomProcessor, "mrt_current_hashes", true⟩]

def stageOneStartupCatalog : List DataObject :=
  stageOneDataCatalog.filter fun object => !atomPublicationCatalog.contains object

def acceptsStageOneSchema (installed : List DataObject) : Bool :=
  installed.length == stageOneStartupCatalog.length && stageOneStartupCatalog.all installed.contains

def rowWriter (table : String) : Option SchemaOwner :=
  ((dataCatalog.find? fun object => object.qualifiedName == table && !object.isView)).map (·.owner)

def schemaReceipt : Shape :=
  .record [("settlement", .literal "committed"), ("tables_commit", digest),
    ("objects", .record (stageOneStartupCatalog.map fun entry =>
      (entry.qualifiedName, .literal (if entry.isView then "view" else "table"))) [])] []

def anechoicStageFields : List (String × Shape) :=
  [("filename", .text), ("filepath", .text), ("header", .json), ("content", .text)]

inductive AnechoicLoadAttemptStatus where
  | started | done | failed
  deriving DecidableEq, Repr

def settlesAnechoicLoad (prior outcome : AnechoicLoadAttemptStatus) : Bool :=
  prior == .started && (outcome == .done || outcome == .failed)

def bookmarksFields : List (String × Shape) :=
  [("name", .text), ("sql", .text)]

#guard stageOneStartupCatalog.length == 17 && atomPublicationCatalog.all stageOneDataCatalog.contains &&
  acceptsStageOneSchema stageOneStartupCatalog &&
  !acceptsStageOneSchema (stageOneStartupCatalog.drop 1) &&
  !acceptsStageOneSchema stageOneDataCatalog

#guard (dataCatalog.map (·.qualifiedName)).eraseDups.length == 29 &&
  rowWriter "atom_processor.ops_startup_reprojection" == none &&
  rowWriter "atom_processor.ops_publication_commits" == some .atomProcessor &&
  rowWriter "anechoic_loader.stg_watch_checkpoint" == some .anechoicLoader &&
  rowWriter "canon.mrt_project" == some .canon &&
  rowWriter "atom_processor.mrt_current_hashes" == none &&
  rowWriter "iwe.bookmarks" == some .iwe

end Anechoic.Programmatic.Endpoint
