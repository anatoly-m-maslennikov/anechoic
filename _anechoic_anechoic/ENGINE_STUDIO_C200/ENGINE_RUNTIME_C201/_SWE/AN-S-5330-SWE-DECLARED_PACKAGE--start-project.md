---
atom_family: SPEC
atom_id: AN-S-5330
container:
  component: C201
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: active
  version: 6
  updated_at: '2026-12-29T01:30:50Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5330@5
---

## Summary

start_project

## Purpose

Start the exact admitted Project once. Keep the existing Project Runtime
scope, start/stop identity, access, and request. For Stage 1 select/open the
admitted database and prepare or verify only the shipped Canonical Model
and matching projection; leave authored Project Config untouched and
unapplied. The ordinary EP38 return settles the one atomic foreground load
for this Project, not registration alone. Sequence the installed launcher's
existing dependent work after that operation returns successfully. Success
is a Unit operation return, not a Project state, separate observation, or
routing credential. `query_run` reads the selected DB; lifecycle file effects
remain separately owned and unchanged. No new owner grants or imports.

Refusal, malformed/unmatched return, unknown settlement, or shutdown is
terminal for this invocation and cannot start dependent work. Preserve only
confirmed effects and keep any independently matched C211 registration for
exact EP39 removal. No retry, redispatch, extra capture, or second registration.
The ordinary atomic transaction keeps its exact marker and receipt; no service
path polls for them or adds a receipt, probe, refresh, or adoption exchange.

## Formal Identity

```lean
import C201

open FormalSpec Anechoic.Programmatic
open Anechoic.Programmatic.Endpoint (EndpointIdentity)
open Anechoic.Programmatic.RuntimeStart (Request)
open Anechoic.Programmatic.CanonicalStart (StartOperation)
open Anechoic.Programmatic.RuntimeProjectAdmission (ProjectAdmission)

def endpoint_identity : EndpointIdentity := ⟨.engineRuntime, "start_project", some .runtime_start_stop⟩
def endpoint_id : String := "EP11"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := Anechoic.Programmatic.RuntimeEndpoint.access
```

## Formal Contract

```lean
def start_project (binding : Api.IpcBinding) : RuntimeEndpoint.Contract access :=
  Anechoic.Programmatic.CanonicalStart.contract binding
```

## Formal Solution

```lean
@[endpoint]
def start_project (installed : InstalledFramework) (admission : ProjectAdmission)
    (registry : ServingRegistry) (runOnce : StartOperation)
    (trace : String) (request : Request) : IO (RuntimeEndpoint.Reply Unit) :=
  Anechoic.Programmatic.CanonicalStart.start installed admission registry runOnce trace request
```
