---
atom_family: SPEC
atom_id: AN-S-5929
container:
  component: C211
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: draft
  version: 1
  updated_at: '2026-12-27T22:34:54+00:00'
---

## Summary

start_loaders

## Purpose

Register the exact Project and stage its foreground input once through the
resident ANECHOIC Loader. Report registration evidence separately from the
staging settlement. A refused or unknown call does not infer a commit or
authorize another dispatch.

## Formal Identity

```lean
import C211

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def endpoint_identity : EndpointIdentity := ⟨.anechoicLoader, "start_loaders", some .runtime_start_stop⟩
def endpoint_id : String := "EP38"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := {}
```

## Formal Contract

```lean
open FormalSpec FormalSpec.Api
open Anechoic.Programmatic.SourceLoaderWire

def start_loaders : RuntimeEndpoint.Contract access where
  binding := loader_ipc
  call_scope := .project_runtime_instance
  caller := .only [.component "Engine Runtime"]
  input := .call "start_loaders" StartRequest
  output := StartOwnerReply
  typed_errors := RuntimeEndpoint.typed_errors AtomicStartReply
  side_effects := .none
  owner_effect := .start_source_loaders
```

## Formal Solution

```lean
open Anechoic.Programmatic.SourceLoaderWire

@[endpoint]
def start_loaders {Watch : Type} (request : StartRequest) (admitted : ProjectBinding)
    (projection : ProjectionIdentity) (ports : StartOwnerPorts Watch) : IO StartOwnerReply :=
  startOwner request admitted projection ports
```
