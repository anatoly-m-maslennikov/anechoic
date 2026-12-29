import RuntimeStart

namespace Anechoic.Programmatic.CanonicalStart

open FormalSpec RuntimeEndpoint
open RuntimeStart (Request)
open RuntimeProjectAdmission (ProjectAdmission ConfiguredProject)

def contract (binding : Api.IpcBinding) : RuntimeEndpoint.Contract where
  binding := binding
  call_scope := .project_runtime_instance
  caller := .only [.external "operator", .component (displayName .apiBackend)]
  input := .call "start_project" Request
  output := Reply Unit
  typed_errors := typed_errors Unit
  side_effects := .none
  owner_effect := .start_project

/-- The existing installed Project owner's single-use startup operation. It uses
    only the admitted inputs. Internally: select/open the fixed database, prepare
    or verify the shipped Canonical basis, then settle the ordinary EP38 call
    (one atomic foreground). Preserve terminal errors and effects in the existing
    owner logic, including matched registration for EP39. No startup probe. -/
abbrev StartOperation := ProjectAdmission → IO (Reply Unit)

def solution_type (spec : RuntimeEndpoint.Contract) : Type :=
  InstalledFramework → ProjectAdmission → ServingRegistry → StartOperation → String →
    spec.input.parameters → IO spec.output

def matchesRequest (request : Request) (selected : ConfiguredProject) : Bool :=
  let boot := selected.boot
  request.project_root == selected.root && request.scope == boot.scope &&
    request.framework_version == boot.frameworkVersion && request.manifest_sha256 == boot.manifest &&
    request.settings_sha256 == boot.settings && request.bootstrap_model_sha256 == boot.shippedModel &&
    request.database == boot.database

def start (installed : InstalledFramework) (admission : ProjectAdmission)
    (registry : ServingRegistry) (runOnce : StartOperation) (trace : String) (request : Request) :
    IO (Reply Unit) := do
  let selected := admission.project
  let boot := selected.boot
  if !matchesRequest request selected || !ownsServingProject registry boot.scope then
    return .error (.invalid_input "Start request does not match the admitted Project")
  if !validBoot installed boot then
    return .error (.internal_error .invalid_settings_basis trace)
  runOnce admission

/-- Ordinary installed-launcher sequencing. Startup errors propagate directly;
    the sibling action is an existing launcher action, not an endpoint or gate. -/
def afterStart {α : Type} (operation : IO (Reply Unit)) (next : IO (Reply α)) : IO (Reply α) := do
  match ← operation with
  | .ok () => next
  | .error error => pure (.error error)

end Anechoic.Programmatic.CanonicalStart
