---
atom_family: SPEC
atom_id: AN-S-5331
container:
  component: C201
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: draft
  version: 3
  updated_at: '2026-12-26T08:55:34Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5331@2
---

## Summary

stop_project

## Purpose

Stop one Project without shutting down the shared Loader. Use the locally
retained registration and a new stop invocation to call the declared loader
stop endpoint once for the exact absolute ANECHOIC folder under the admitted
Project root. The Project Manifest's folder name alone is not that path. Do not infer
settlement from an empty acknowledgment, from another registration or
invocation, or from a lost reply. If startup confirmed registration but
initial staging failed, retain its matching EP38 registration receipt and
use it for a later explicit removal. Never use database settlement as a
substitute for the registration receipt. Distinguish a Project whose loader
registration was never started from one whose registration cannot be
confirmed after dispatch. Do not release a Project with unknown registration
state, even when the Runtime has no watcher receipt.
Only release the Project binding after the required removal and the Runtime
owner's own shutdown both settle. A failed or uncertain stop does not support
retry, replay, or release of the binding. Other Projects remain registered.

## Formal Identity

```lean
import C201

open FormalSpec Anechoic.Programmatic
open Anechoic.Programmatic.Endpoint (EndpointIdentity)

def endpoint_identity : EndpointIdentity := ⟨.engineRuntime, "stop_project", some .runtime_start_stop⟩
def endpoint_id : String := "EP12"
```

## Formal Access

```lean
import SourceLoaderWire

def access : FormalSpec.Api.Access := Anechoic.Programmatic.RuntimeEndpoint.access
```

## Formal Contract

```lean
structure StoppedProject where
  scope : RuntimeScope
  registry : ServingRegistry

inductive ProjectStopObservation where
  | refused
  | unknown
  | stopped (scope : RuntimeScope) (terminal : RuntimeState)

def stop_project (binding : Api.IpcBinding) : RuntimeEndpoint.Contract access where
  binding := binding
  call_scope := .project_runtime_instance
  caller := .only [.external "operator"]
  input := .call "stop_project" RuntimeScope
  output := RuntimeEndpoint.Reply StoppedProject
  typed_errors := RuntimeEndpoint.typed_errors StoppedProject
  side_effects := .none
  owner_effect := .stop_owned_project
```

## Formal Solution

```lean
namespace Solution

open RuntimeEndpoint
open Anechoic.Programmatic.SourceLoaderWire

inductive RegistrationState where
  | not_started
  | confirmed (receipt : RegistrationReceipt)
  | unknown

-- The context argument is for the local IPC adapter, not an endpoint argument.
abbrev RemoveRegistration := RemovalEvidence → String → StopReply

def settle_removal (admission : RuntimeProjectAdmission.ProjectAdmission)
    (registration : RegistrationReceipt) (invocation : String) (remove : RemoveRegistration)
    (trace : String) : RuntimeEndpoint.Reply Unit := do
  let expected := registration.project
  let root := admission.project.root
  let folder := root ++ (if root.endsWith "/" then "" else "/") ++ admission.project.anechoic_folder
  let scope := admission.project.boot.scope
  let request : RemovalEvidence := ⟨expected, registration.attempt_id, invocation⟩
  let unknown := CallError.internal_error (.stop_outcome_unknown scope) trace
  if expected.scope != scope || expected.anechoic_folder != folder ||
      expected.manifest != admission.project.boot.manifest ||
      expected.database.path != admission.project.database_path ||
      !request.matches expected registration.attempt_id then throw unknown
  let reply := remove request folder
  let _ ← reply
  if !accepts_removal folder request expected registration.attempt_id reply then throw unknown

@[endpoint]
def stop_project (admission : RuntimeProjectAdmission.ProjectAdmission)
    (registry : ServingRegistry) (state : RuntimeState) (registration : RegistrationState)
    (invocation : String) (remove : RemoveRegistration) (stop : RuntimeScope → ProjectStopObservation)
    (trace : String) (scope : RuntimeScope) : RuntimeEndpoint.Reply StoppedProject := do
  if !ownsServingProject registry scope || admission.project.boot.scope != scope ||
      state.config.map BootInput.scope != some scope then
    throw (.invalid_input "Invalid Project stop scope")
  match registration, state.watcher with
  | .confirmed retained, watcher =>
    if watcher.any (fun installed => installed.id != retained.project.watcher_id) then
      throw (.internal_error (.stop_outcome_unknown scope) trace)
    settle_removal admission retained invocation remove trace
  | .unknown, _ | .not_started, some _ =>
    throw (.internal_error (.stop_outcome_unknown scope) trace)
  | .not_started, none => pure ()
  let unknown := CallError.internal_error (.stop_outcome_unknown scope) trace
  match stop scope with
  | .refused => throw (.internal_error .stop_refused trace)
  | .unknown => throw unknown
  | .stopped settled terminal =>
    if terminal.watcher.isSome || terminal.config.isSome then throw unknown
    match releaseServingProject registry scope settled terminal with
    | some released => pure ⟨scope, released⟩
    | none => throw unknown

end Solution
```
