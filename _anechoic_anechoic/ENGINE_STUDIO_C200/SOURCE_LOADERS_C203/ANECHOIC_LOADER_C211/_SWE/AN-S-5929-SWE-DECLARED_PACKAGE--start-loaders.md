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
  status: active
  version: 3
  updated_at: '2026-12-29T01:30:50Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5929@2
---

## Summary

start_loaders

## Purpose

Register the exact admitted Project and capture/load its foreground once
through the resident ANECHOIC Loader and shipped Canonical program. Return
ordinary settlement on the same EP38 call. Registration is separate: it
cannot imply a database commit. EP23 checks projection coverage inside the
same atomic staging and publication transaction before recording its marker.
Its existing correlated commit and result settle the load; no second write
or independent startup observation is required.

On refused, incomplete or unknown settlement, return the terminal error and
only confirmed effects. If inventory reports `read_source` after registration
and before EP23 dispatch, keep the matched registration for EP39 and return no
confirmed database effect. A broken exchange is not proof of abort or removal.
Do not retry or capture/register again. Only after successful foreground,
ordinary serialized continuous work uses the same registration, ordered
observations and Canonical program; no startup barrier, continuation, or
separate probe.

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
