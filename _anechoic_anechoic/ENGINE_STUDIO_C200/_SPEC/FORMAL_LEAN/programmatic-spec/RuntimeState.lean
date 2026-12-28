import RuntimeReceipts

namespace Anechoic.Programmatic

inductive FormalBuild where
  | idle | modelNext (input : FormalInput)
  | structureNext (input : FormalInput) (model : String)
  | architectureNext (input : FormalInput) (model structurePin : String)
  | staged (basis : FormalBasis)
  deriving DecidableEq, Repr

def FormalBuild.input : FormalBuild → Option FormalInput
  | .idle => none
  | .modelNext input | .structureNext input _ | .architectureNext input _ _ => some input
  | .staged basis => some basis.input

inductive BootStage where
  | stopped | modelLoaded | databaseOpen | schemaReady | anechoicRunning | terminated
  deriving DecidableEq, Repr

structure CommittedStructureBasis where
  structure_pin : String
  model_pin : String
  identity_pin : String
  deriving DecidableEq, Repr

structure StartupWriter where
  path : String
  server_instance : String
  connection_id : String
  deriving DecidableEq, Repr

structure RuntimeState where
  stage : BootStage := .stopped
  stoppedScope : Option RuntimeScope := none
  config : Option BootInput := none
  bootstrapManifest : Option String := none
  databaseOpening : Option DatabaseOpening := none
  databaseProvision : Option DatabaseProvisionCommit := none
  startupWriter : Option StartupWriter := none
  watcher : Option WatcherAdmission := none
  anechoicPin : Option String := none
  startupModel : Option String := none
  startupStructure : Option CommittedStructureBasis := none
  publishedModel : Option String := none
  atomProjectionJob : Option Endpoint.AtomProjectionRequest := none
  stagingRelease : Option (String × String) := none
  publishedAtoms : Option String := none
  publishedAtomStage : Option String := none
  implementationPin : Option String := none
  implementationCursor : Option String := none
  implementationSchemaBasis : Option FormalBasis := none
  foregroundPin : Option String := none
  archivePin : Option String := none
  foreground : Option ForegroundReceipt := none
  formalBuild : FormalBuild := .idle
  formalJobs : List String := []
  activeBasis : Option FormalBasis := none
  activeManifest : Option String := none
  committedManifest : Option ManifestCommit := none
  implementation : Option ImplementationStart := none
  deriving DecidableEq, Repr

def RuntimeState.matchesForeground (state : RuntimeState) (receipt : ForegroundReceipt) : Bool :=
  state.stage == .anechoicRunning && state.config.any (fun boot =>
    receipt.scope == boot.scope && receipt.publisher == .atomProjection &&
      receipt.frameworkVersion == boot.frameworkVersion && receipt.model == state.startupModel.getD boot.shippedModel &&
      state.bootstrapManifest == some receipt.manifest &&
      state.foregroundPin == some receipt.anechoicGeneration && !receipt.publication.isEmpty)

def RuntimeState.apiReady (state : RuntimeState) : Bool :=
  state.foreground.any state.matchesForeground

def RuntimeState.foregroundReadyFor (state : RuntimeState) (scope : RuntimeScope) : Bool :=
  state.apiReady && state.config.any (·.scope == scope)

def RuntimeState.archiveComplete (state : RuntimeState) : Bool := state.archivePin.isSome

def RuntimeState.implementationRunning (state : RuntimeState) : Bool := state.implementation.isSome

def RuntimeState.activeModel (state : RuntimeState) : Option String :=
  match state.activeBasis with
  | some basis => some basis.model
  | none => state.startupModel.orElse fun _ => state.config.map BootInput.shippedModel

/-- Atom projection follows C213's committed Model even if a later formal builder fails. -/
def RuntimeState.projectionModel (state : RuntimeState) : Option String :=
  state.publishedModel.orElse fun _ => state.activeModel

end Anechoic.Programmatic
