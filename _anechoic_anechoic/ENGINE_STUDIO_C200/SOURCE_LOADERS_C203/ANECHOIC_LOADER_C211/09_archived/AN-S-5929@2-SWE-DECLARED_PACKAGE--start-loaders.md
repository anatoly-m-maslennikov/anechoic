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
  status: archived
  version: 2
  updated_at: '2026-12-28T23:41:32Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5929@1
---

## Summary

start_loaders

## Purpose

Register the exact Project and stage its foreground input once through the
resident ANECHOIC Loader. Engine Runtime dispatches once and does not wait
for the application reply to decide Ready. Keep registration evidence
separate from staging settlement. The initial EP23 load writes its completion
marker in the same Project database transaction as staging and publication,
after checking exact projection coverage. Do not add a post-commit reporting
write. A refused, incomplete or unknown outcome does not count as Ready or
authorize another dispatch. Preserve separately confirmed effects without
reporting success.

Report terminal errors on the existing EP38 call. This is independent of
whether EP23 opened an attempt. In particular, if initial inventory fails
with `read_source` after watcher registration but before EP23 dispatch,
return that error with the exact registration and no confirmed database
effects. Keep the registration for EP39 to remove; the error itself does not
remove it. A missing or incomplete response does not confirm registration,
removal or a database abort. Do not write another row to report these errors.
The successful EP38 response is not a prerequisite for observing foreground
completion.

EP38 registers and performs one foreground only. C211 holds continuous
dispatch and retains the original watch and ordered observations while
startup settles. The C211 owner's separately typed private startup
continuation releases that barrier on the same registration; it does not
dispatch EP38 again. A correlated EP38 reply attests only its own effects,
not startup activation or Ready. Do not infer settlement from the load
attempt status or add a public tool.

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
