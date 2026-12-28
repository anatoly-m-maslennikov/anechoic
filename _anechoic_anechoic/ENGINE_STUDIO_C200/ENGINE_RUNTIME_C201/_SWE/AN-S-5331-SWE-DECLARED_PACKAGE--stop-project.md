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
  status: active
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
def access : FormalSpec.Api.Access := Anechoic.Programmatic.RuntimeEndpoint.access
```

## Formal Contract

```lean
def stop_project (binding : Api.IpcBinding) : RuntimeEndpoint.Contract access :=
  Anechoic.Programmatic.RuntimeStop.contract binding
```

## Formal Solution

```lean
open RuntimeStop (OwnerObservation StoppedProject)
open RuntimeProjectAdmission (ProjectAdmission RegistrationState)
open SourceLoaderWire (StopRequest StopReply)

@[endpoint]
def stop_project (admission : ProjectAdmission) (registry : ServingRegistry) (state : RuntimeState)
    (registration : RegistrationState) (invocation : String) (remove : StopRequest → StopReply)
    (stop : RuntimeScope → OwnerObservation) (trace : String) (scope : RuntimeScope) :
    RuntimeEndpoint.Reply StoppedProject :=
  RuntimeStop.stop_owned_project admission registry state registration invocation remove stop trace scope
```
