import DraftC201StructureOutcomeRead
import DraftC201ReadStartupProjection
import RuntimeStart
import DbAdapter

namespace Anechoic.Programmatic.DatabaseStartupReview

open FormalSpec RuntimeEndpoint
open Anechoic.LocalDatabase (Connection)
open RuntimeProjectAdmission (ConfiguredProject ProjectAdmission)
open RuntimeStart (Request StartedProject)
open Endpoint (DatabaseAdmission Scope admitsDbOpening)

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

/-- Internal DB and owner observations from the admitted startup. This is
    neither an endpoint input nor a wire reply from a startup operation. -/
structure StartupObservations where
  reader : Connection .ro
  canonical : ForegroundSelection
  projection : StartupProjectionRead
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
  unless acceptsInitialBasis project state observed do invalidStartup trace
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

/-- EP11 admits the existing request, but only the complete DB-directed chain
    can expose Ready. An older inline foreground receipt cannot bypass it. -/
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
