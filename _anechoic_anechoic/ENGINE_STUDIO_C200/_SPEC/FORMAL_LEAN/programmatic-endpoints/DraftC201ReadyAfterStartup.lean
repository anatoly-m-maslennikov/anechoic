import DraftC201StructureOutcomeRead
import DraftC201ReadStartupProjection
import StartupLoaderAdoption
import RuntimeStart
import DbAdapter

namespace Anechoic.Programmatic.DatabaseStartupReview

open FormalSpec RuntimeEndpoint
open Anechoic.LocalDatabase (Connection)
open RuntimeProjectAdmission (ConfiguredProject ProjectAdmission)
open RuntimeStart (Request StartedProject)
open Endpoint (DatabaseAdmission Scope admitsDbOpening)
open SourceLoaderWire.StartupAdoption (Activation AdoptionObservation assessAdoption)

structure OwnerReadOpening where
  credentialRef : String
  admission : DatabaseAdmission
  receipt : DatabaseOpening

structure LifecycleVerification where
  projectRoot : String
  controlRoot : String
  foreground : ForegroundReceipt
  structurePin : String
  opening : OwnerReadOpening

private def OwnerReadOpening.matches (opening : OwnerReadOpening) (owner : Component)
    (project : ConfiguredProject) : Bool :=
  let scope := project.boot.scope
  !opening.credentialRef.isEmpty && opening.admission.originalCaller == owner &&
    opening.admission.observedScope == (⟨scope.project, scope.runtime, scope.instanceId⟩ : Scope) &&
    opening.admission.call.database == project.boot.database &&
    opening.admission.call.operation == .openConnection .ro &&
    admitsDbOpening opening.admission opening.receipt

/-- Independently issued launch and original registration context, not an EP38 reply. -/
structure StartupLoaderSelection where
  launch : String
  issued : SourceLoaderWire.StartExpectation

/-- Internal DB and owner observations from the admitted startup. This is
    neither an endpoint input nor a wire reply from a startup operation. -/
structure StartupObservations where
  reader : Connection .ro
  canonical : ForegroundSelection
  projection : StartupProjectionRead
  loader : StartupLoaderSelection
  activation : AdoptionObservation
  structureAttempt : Option String
  lifecycle : Option LifecycleVerification
  query : Option OwnerReadOpening

private def acceptsInitialBasis (project : ConfiguredProject) (state : RuntimeState)
    (observed : StartupObservations) : Bool :=
  let initial := observed.canonical
  let boot := project.boot
  state.config == some boot && initial.scope.project == boot.scope.project &&
    initial.scope.runtime == boot.scope.runtime && initial.scope.instance_id == boot.scope.instanceId &&
    initial.scope.database == boot.database.name && initial.scope.storage == boot.database.storageId &&
    state.databaseOpening.any (fun opening => opening.connection.handle == observed.reader.connection_id &&
      verifiesOpening boot.openingCall opening) &&
    observed.reader.matches ⟨project.database_path⟩ initial.scope.server &&
    (if state.foreground.isSome then true else state.startupModel == some initial.model)

/-- Correlate the independently issued EP38 context, never its success payload. -/
private def matchesIssuedLoader (project : ConfiguredProject) (state : RuntimeState)
    (initial : ForegroundSelection) (issued : SourceLoaderWire.StartExpectation) : Bool :=
  let binding := issued.project
  let boot := project.boot
  issued.matches binding && binding.scope == boot.scope && binding.manifest == boot.manifest &&
    binding.anechoic_folder == project.anechoic_path && binding.anechoic_roots == boot.anechoicRoots &&
    binding.database.path == project.database_path && binding.storage_id == initial.scope.storage &&
    binding.server_instance == initial.scope.server && issued.attempt_id == initial.attempt &&
    issued.foreground_generation == initial.generation && issued.projection.model == initial.model &&
    issued.projection.artifact == initial.artifact &&
    state.watcher.all (fun watcher => watcher.scope == binding.scope && watcher.id == binding.watcher_id &&
      watcher.anechoicRoots == binding.anechoic_roots && watcher.implementationRoots == boot.implementationRoots)

private def expectedActivation (final : FinalStartupProjection) (job : Option String) : Activation :=
  match job with
  | none => .initial
  | some issued => .changed issued final.publication ⟨final.effective.model, final.effective.artifact⟩

private def verifiedToolStartup (project : ConfiguredProject) (foreground : ForegroundReceipt)
    (structurePin : String) (lifecycle : LifecycleVerification) (query : OwnerReadOpening) : Bool :=
  lifecycle.projectRoot == project.root && lifecycle.controlRoot == project.root ++ "/" ++ project.anechoic_folder &&
    lifecycle.foreground == foreground && lifecycle.structurePin == structurePin &&
    lifecycle.opening.matches .atomLifecycle project && query.matches .workbench project &&
    lifecycle.opening.credentialRef != query.credentialRef &&
    lifecycle.opening.receipt.connection.handle != query.receipt.connection.handle

private def pendingUnlessPresent (value : Option α) : OptionT Reply α := .ok value

private def invalidStartup (trace : String) : OptionT Reply α :=
  .error (.internal_error .invalid_settings_basis trace)

private def checked (trace : String) (value : Option α) : OptionT Reply α :=
  match value with
  | some exact => pure exact
  | none => invalidStartup trace

def readyAfterStartup (project : ConfiguredProject) (state : RuntimeState)
    (observed : StartupObservations) (trace : String) : OptionT Reply StartedProject := do
  let loader := observed.loader
  unless acceptsInitialBasis project state observed &&
      matchesIssuedLoader project state observed.canonical loader.issued &&
      !loader.launch.trimAscii.isEmpty && !observed.canonical.startup.trimAscii.isEmpty do invalidStartup trace
  match observed.activation with
  | .refused _ | .unknown _ | .stopped _ => invalidStartup trace
  | _ => pure ()
  let final ← match (readStartupProjection ⟨project.database_path⟩ observed.reader
      observed.canonical observed.projection).run with
    | .ok result => pendingUnlessPresent result
    | .error _ => invalidStartup trace
  let expected : SourceLoaderWire.StartupAdoption.Binding :=
    ⟨loader.launch, ⟨loader.issued.project, loader.issued.attempt_id⟩, final.canonical⟩
  let activation := expectedActivation final observed.projection.reprojectionJob
  match assessAdoption expected activation observed.activation with
  | .matched => pure ()
  | .pending => pendingUnlessPresent (none : Option Unit)
  | _ => invalidStartup trace
  let attempt ← pendingUnlessPresent observed.structureAttempt
  let selection : StructureSelection := ⟨final, attempt⟩
  let readStructure := do
    let call ← structureOutcomeRead ⟨project.database_path⟩ observed.reader selection
    let rows ← observed.projection.read call
    decodeStructureOutcome selection rows
  let structureRow ← match readStructure with
    | .ok value => pendingUnlessPresent value
    | .error _ => invalidStartup trace
  let structurePin ← checked trace (structureBasisForStartup selection (some structureRow))
  let lifecycle ← pendingUnlessPresent observed.lifecycle
  let query ← pendingUnlessPresent observed.query
  let boot := project.boot
  let ready : ForegroundReceipt := ⟨boot.scope, .atomProjection, boot.frameworkVersion,
    final.effective.model, boot.manifest, final.effective.generation, final.publication⟩
  unless verifiedToolStartup project ready structurePin lifecycle query do invalidStartup trace
  match state.foreground with
  | some old => if old == ready && state.matchesForeground old then pure ⟨state, .ready old⟩ else invalidStartup trace
  | none => do
    let prepared := { state with
      startupModel := some final.effective.model
      foregroundPin := some final.effective.generation }
    let published ← checked trace (commitForeground prepared ready)
    pure ⟨published, .ready ready⟩

abbrev StartupProgress := Except Fault (Option StartupObservations)

def solution_type (contract : RuntimeEndpoint.Contract) : Type :=
  InstalledFramework → ProjectAdmission → ServingRegistry → RuntimeState → StartupProgress → String →
    contract.input.parameters → contract.output

/-- EP11 requires the complete database-directed chain and the matching C211
    activation. Neither an old foreground receipt nor EP38 success bypasses it. -/
def start_project (installed : InstalledFramework) (admission : ProjectAdmission)
    (registry : ServingRegistry) (state : RuntimeState) (observed : StartupProgress)
    (trace : String) (request : Request) : Reply StartedProject := do
  let admitted ← RuntimeStart.start_admitted_project installed admission registry state trace request
  match observed with
  | .error cause => throw (.internal_error cause trace)
  | .ok observations =>
    let ready ← (do
      let next ← pendingUnlessPresent observations
      readyAfterStartup admission.project admitted.state next trace).run
    match ready with
    | some ready => pure ready
    | none =>
      if admitted.state.foreground.isSome then throw (.internal_error .invalid_settings_basis trace)
      else pure ⟨admitted.state, .starting⟩

end Anechoic.Programmatic.DatabaseStartupReview
