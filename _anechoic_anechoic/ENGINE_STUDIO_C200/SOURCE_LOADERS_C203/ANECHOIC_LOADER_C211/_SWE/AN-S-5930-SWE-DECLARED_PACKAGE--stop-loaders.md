---
atom_family: SPEC
atom_id: AN-S-5930
container:
  component: C211
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: active
  version: 1
  updated_at: '2026-12-27T22:34:54+00:00'
---

## Summary

stop_loaders

## Purpose

Remove only the exact settled Project registration through the resident
ANECHOIC Loader. Confirm removal for the selected Project, original start
attempt and distinct removal invocation only after its watcher is removed.
An explicit refusal or unknown outcome does not confirm removal.

## Formal Identity

```lean
import C211

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def endpoint_identity : EndpointIdentity := ⟨.anechoicLoader, "stop_loaders", some .runtime_start_stop⟩
def endpoint_id : String := "EP39"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := {}
```

## Formal Contract

```lean
open FormalSpec FormalSpec.Api
open Anechoic.Programmatic.SourceLoaderWire

def stop_loaders : RuntimeEndpoint.Contract access where
  binding := loader_ipc
  call_scope := .project_runtime_instance
  caller := .only [.component "Engine Runtime"]
  input := .call "stop_loaders" StopRequest
  output := StopReply
  typed_errors := RuntimeEndpoint.typed_errors RemovalReceipt
  side_effects := .none
  owner_effect := .stop_source_loaders
```

## Formal Solution

```lean
open Anechoic.Programmatic.SourceLoaderWire

@[endpoint]
def stop_loaders {Watch : Type} (request : StopRequest) (admitted : ProjectBinding)
    (retained : Option (RetainedRegistration Watch))
    (removeWatcher : Watch → IO Bool) (trace : String) : IO (StopOwnerResult Watch) :=
  stopOwner request admitted retained removeWatcher trace
```
