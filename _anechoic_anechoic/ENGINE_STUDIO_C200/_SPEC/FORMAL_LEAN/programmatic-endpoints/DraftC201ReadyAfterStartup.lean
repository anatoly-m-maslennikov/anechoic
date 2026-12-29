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
open SourceLoaderWire.StartupAdoption (Activation AdoptionObservation AdoptionRequest Binding PreparedBasis assessAdoption)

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
  startup : String
  issued : SourceLoaderWire.StartExpectation

/-- Internal DB and owner observations from the admitted startup. This is
    neither an endpoint input nor a wire reply from a startup operation. -/
structure StartupObservations where
  reader : Connection .ro
  canonical : ForegroundSelection
  projection : StartupProjectionRead
  loader : StartupLoaderSelection
  barrier : Option (Binding × AdoptionObservation)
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
    state.startupModel == some initial.model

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

/-- Original inputs and verified owner bases retained before the loader can drain. -/
structure PreparedReady where
  private mk ::
  boot : BootInput
  opening : DatabaseOpening
  watcher : Option WatcherAdmission
  startupCursor : Option String
  pin : PreparedBasis
  projection : FinalStartupProjection
  ready : ForegroundReceipt
  structureBasis : ObservedStructure
  lifecycle : LifecycleVerification
  query : OwnerReadOpening

structure ActivationIssued where
  private mk ::
  preparation : PreparedReady

inductive ActivationPhase where
  | prepared (basis : PreparedReady)
  | issued (basis : ActivationIssued)

structure ActivationProgress where
  current : StartupLoaderSelection
  phase : ActivationPhase
  observation : AdoptionObservation

private def PreparedReady.matches (basis : PreparedReady) (project : ConfiguredProject)
    (state : RuntimeState) (current : StartupLoaderSelection) : Bool :=
  let binding := basis.pin.binding
  basis.boot == project.boot && state.config == some basis.boot && state.stage == .anechoicRunning &&
    state.bootstrapManifest == some basis.ready.manifest && state.databaseOpening == some basis.opening &&
    state.watcher == basis.watcher &&
    current.launch == binding.launch && current.startup == binding.foreground.startup &&
    current.issued.project == binding.registration.project && current.issued.attempt_id == binding.registration.attempt_id &&
    matchesIssuedLoader project state binding.foreground current.issued &&
    state.foregroundPin.all (· == basis.ready.anechoicGeneration) &&
    (if state.foreground.isSome then state.foreground == some basis.ready && state.matchesForeground basis.ready
     else state.startupModel == some binding.foreground.model)

private def pendingUnlessPresent (value : Option α) : OptionT Reply α := .ok value

private def invalidStartup (trace : String) : OptionT Reply α :=
  .error (.internal_error .invalid_settings_basis trace)

private def checked (trace : String) (value : Option α) : OptionT Reply α :=
  match value with
  | some exact => pure exact
  | none => invalidStartup trace

/-- One read tick while the original barrier is held. Never run after issue. -/
def prepareReady (project : ConfiguredProject) (state : RuntimeState)
    (observed : StartupObservations) (trace : String) : OptionT Reply PreparedReady := do
  let loader := observed.loader
  unless acceptsInitialBasis project state observed && state.foreground.isNone && state.stage == .anechoicRunning &&
      state.bootstrapManifest == some project.boot.manifest &&
      state.anechoicPin.all (· == observed.canonical.generation) &&
      state.foregroundPin.all (· == observed.canonical.generation) &&
      matchesIssuedLoader project state observed.canonical loader.issued &&
      !loader.launch.trimAscii.isEmpty && !loader.startup.trimAscii.isEmpty &&
      loader.startup == observed.canonical.startup do invalidStartup trace
  let expected : Binding := ⟨loader.launch, ⟨loader.issued.project, loader.issued.attempt_id⟩, observed.canonical⟩
  let (held, status) ← pendingUnlessPresent observed.barrier
  unless held == expected do invalidStartup trace
  let .pending := status | invalidStartup trace
  let opening ← checked trace state.databaseOpening
  let final ← match (readStartupProjection ⟨project.database_path⟩ observed.reader
      observed.canonical observed.projection).run with
    | .ok result => pendingUnlessPresent result
    | .error _ => invalidStartup trace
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
  let pin : PreparedBasis := ⟨expected, expectedActivation final observed.projection.reprojectionJob,
    final.publication, attempt, structurePin⟩
  pure ⟨boot, opening, state.watcher, state.anechoicPin, pin, final, ready, structureRow, lifecycle, query⟩

/-- Replace the held phase with `issued` before sending the single existing
    startup continuation. Pending observations never authorize another send. -/
def issueActivation (project : ConfiguredProject) (state : RuntimeState)
    (progress : ActivationProgress) (trace : String) : Reply (ActivationIssued × AdoptionRequest) := do
  let .prepared basis := progress.phase | throw (.internal_error .invalid_settings_basis trace)
  let .pending := progress.observation | throw (.internal_error .invalid_settings_basis trace)
  unless basis.matches project state progress.current && state.foreground.isNone &&
      state.anechoicPin == basis.startupCursor do
    throw (.internal_error .invalid_settings_basis trace)
  pure (⟨basis⟩, ⟨basis.pin⟩)

/-- Consume retained owner evidence only. Continuous staging may already have
    advanced; no marker, latest-STG Config, Structure, or tool reread is allowed. -/
def readyAfterStartup (project : ConfiguredProject) (state : RuntimeState)
    (progress : ActivationProgress) (trace : String) : OptionT Reply StartedProject := do
  let basis := match progress.phase with | .prepared basis => basis | .issued issued => issued.preparation
  unless basis.matches project state progress.current do invalidStartup trace
  match progress.phase, assessAdoption basis.pin progress.observation with
  | .issued _, .matched => pure ()
  | _, .pending => pendingUnlessPresent (none : Option Unit)
  | _, _ => invalidStartup trace
  let ready := basis.ready
  match state.foreground with
  | some old => if old == ready && state.matchesForeground old then pure ⟨state, .ready old⟩ else invalidStartup trace
  | none => do
    let prepared := { state with
      startupModel := some ready.model
      foregroundPin := some ready.anechoicGeneration }
    let published ← checked trace (commitForeground prepared ready)
    pure ⟨published, .ready ready⟩

abbrev StartupProgress := Except Fault (Option ActivationProgress)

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
