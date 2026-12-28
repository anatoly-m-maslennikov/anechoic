import RuntimeStartupBasis

namespace Anechoic.Programmatic

inductive Loader where
  | anechoic | implementation
  deriving DecidableEq, Repr

inductive ParserScope where
  | sourceFormat | implementationSchema
  deriving DecidableEq, Repr

def parserScope : Loader → ParserScope
  | .anechoic => .sourceFormat
  | .implementation => .implementationSchema

structure WatcherAdmission where
  scope : RuntimeScope
  id : String
  anechoicRoots : List String
  implementationRoots : List String
  deriving DecidableEq, Repr

def WatcherAdmission.roots (watcher : WatcherAdmission) : Loader → List String
  | .anechoic => watcher.anechoicRoots
  | .implementation => watcher.implementationRoots

inductive ChangeEffect where
  | created (path : String) | changed (path : String)
  | renamed (fromPath toPath : String) | removed (path : String)
  deriving DecidableEq, Repr

def ChangeEffect.paths : ChangeEffect → List String
  | .created path | .changed path | .removed path => [path]
  | .renamed fromPath toPath => [fromPath, toPath]

structure FormalInput where
  scope : RuntimeScope
  invocationId : String
  manifest : String
  anechoicGeneration : String
  hashes : FormalDeclaredHashes
  deriving DecidableEq, Repr

structure FormalReceipt where
  scope : RuntimeScope
  invocationId : String
  manifest : String
  anechoicGeneration : String
  publisher : Component
  output : String
  model : Option String := none
  structurePin : Option String := none
  deriving DecidableEq, Repr

def FormalReceipt.matches (receipt : FormalReceipt) (input : FormalInput)
    (owner : Component) (model structurePin : Option String) : Bool :=
  receipt.scope == input.scope && receipt.invocationId == input.invocationId &&
    receipt.manifest == input.manifest && receipt.anechoicGeneration == input.anechoicGeneration &&
    receipt.publisher == owner && !receipt.output.isEmpty &&
    receipt.model == model && receipt.structurePin == structurePin

structure FormalBasis where
  input : FormalInput
  model : String
  structurePin : String
  architecturePin : String
  deriving DecidableEq, Repr

inductive StagingPhase where
  | foreground | archiveComplete | continuous
  deriving DecidableEq, Repr

structure StagingReceipt where
  scope : RuntimeScope
  loader : Loader
  watcher : String
  generation : String
  previousGeneration : Option String
  coveredPaths : List String
  effects : List ChangeEffect
  parseIssues : List String
  phase : StagingPhase
  schemaBasis : Option FormalBasis := none
  coveredSince : Option String := none
  coveredThrough : Option String := none
  deriving DecidableEq, Repr

structure ForegroundReceipt where
  scope : RuntimeScope
  publisher : Component
  frameworkVersion : String
  model : String
  manifest : String
  anechoicGeneration : String
  publication : String
  deriving DecidableEq, Repr

structure ManifestCommit where
  scope : RuntimeScope
  publisher : Component
  previousManifest : String
  manifest : String
  anechoicGeneration : String
  tablesCommit : String
  deriving DecidableEq, Repr

structure ImplementationStart where
  scope : RuntimeScope
  watcher : String
  basis : FormalBasis
  coverageCursor : String
  deriving DecidableEq, Repr

namespace Endpoint

structure AtomProjectionRequest where
  scope : RuntimeScope
  jobId : String
  anechoicGeneration : String
  manifest : String
  model : String
  bootstrapVersion : Option String := none
  deriving DecidableEq, Repr

end Endpoint

end Anechoic.Programmatic
