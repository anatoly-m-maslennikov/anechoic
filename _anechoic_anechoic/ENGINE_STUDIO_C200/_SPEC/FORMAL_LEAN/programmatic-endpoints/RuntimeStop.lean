import RuntimeProjectAdmission

namespace Anechoic.Programmatic.RuntimeStop

open FormalSpec RuntimeEndpoint SourceLoaderWire
open RuntimeProjectAdmission (ConfiguredProject ProjectAdmission RegistrationState)

/-- Only the serving process owner can observe settlement for the requested Runtime. -/
inductive OwnerObservation where
  | refused
  | unknown
  | stopped (scope : RuntimeScope) (watcher : Option String) (terminal : RuntimeState)

structure StoppedProject where
  private mk ::
  scope : RuntimeScope
  registry : ServingRegistry

def contract (binding : Api.IpcBinding) : RuntimeEndpoint.Contract where
  binding := binding
  call_scope := .project_runtime_instance
  caller := .only [.external "operator"]
  input := .call "stop_project" RuntimeScope
  output := Reply StoppedProject
  typed_errors := typed_errors StoppedProject
  side_effects := .none
  owner_effect := .stop_owned_project

def solution_type (contract : RuntimeEndpoint.Contract) : Type :=
  ProjectAdmission → ServingRegistry → RuntimeState → RegistrationState → String →
    (StopRequest → StopReply) → (RuntimeScope → OwnerObservation) → String →
    contract.input.parameters → contract.output

private def matchesRegistration (project : ConfiguredProject) (state : RuntimeState)
    (issued : StartExpectation) (receipt : RegistrationReceipt) : Bool :=
  let binding := issued.project
  let boot := project.boot
  project.loader_request.valid && binding.anechoic_folder == project.anechoic_path &&
    issued.matches binding && receipt.project == binding && receipt.attempt_id == issued.attempt_id &&
    binding.scope == boot.scope && binding.manifest == boot.manifest &&
    binding.anechoic_roots == boot.anechoicRoots && binding.database.path == project.database_path &&
    binding.storage_id == boot.database.storageId && !binding.server_instance.trimAscii.isEmpty &&
    state.startupWriter.all (fun writer =>
      writer.path == binding.database.path && writer.server_instance == binding.server_instance) &&
    state.watcher.all (fun watcher => watcher.scope == binding.scope && watcher.id == binding.watcher_id &&
      watcher.anechoicRoots == binding.anechoic_roots && watcher.implementationRoots == boot.implementationRoots)

def stop_owned_project (admission : ProjectAdmission) (registry : ServingRegistry) (state : RuntimeState)
    (registration : RegistrationState) (invocation : String) (remove : StopRequest → StopReply)
    (stop : RuntimeScope → OwnerObservation) (trace : String) (scope : RuntimeScope) : Reply StoppedProject := do
  if !ownsServingProject registry scope || admission.project.boot.scope != scope ||
      state.config.map BootInput.scope != some scope then
    throw (.invalid_input "Invalid Project stop scope")
  let unknown := CallError.internal_error (.stop_outcome_unknown scope) trace
  match registration with
  | .not_started => if state.watcher.isSome then throw unknown
  | .outcome_unknown => throw unknown
  | .confirmed issued receipt =>
    unless matchesRegistration admission.project state issued receipt do throw unknown
    let context : RemovalEvidence := ⟨issued.project, issued.attempt_id, invocation⟩
    unless removalInvocationValid context do throw (.invalid_input "Expected a fresh stop invocation")
    let folder := admission.project.anechoic_path
    let removed ← remove ⟨folder, context⟩
    unless accepts_removal folder context issued.project issued.attempt_id (.ok removed) do throw unknown
  match stop scope with
  | .refused => throw (.internal_error .stop_refused trace)
  | .unknown => throw unknown
  | .stopped settled watcher terminal =>
    if watcher != state.watcher.map WatcherAdmission.id || terminal.watcher.isSome || terminal.config.isSome then
      throw unknown
    match releaseServingProject registry scope settled terminal with
    | some released => pure ⟨scope, released⟩
    | none => throw unknown

end Anechoic.Programmatic.RuntimeStop
