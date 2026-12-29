---
atom_family: SPEC
atom_id: AN-S-5371
container:
  component: C206
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: active
  version: 5
  updated_at: '2026-12-28T16:31:25Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5371@3
---

## Summary

invoke_tool

## Purpose

Dispatch only the public two C218 lifecycle tools and C221 `query_run`, on the
same exact authenticated Project/control/instance selection and shipped
Canonical Model used by the catalog. Do not request Project Ready or a startup
receipt. Preserve owner routing, grants, scope and exchange correlation and
terminal replies; unknown is not replayed and no route falls back to Current.

C218 settles its own file effects. C221 owns its Project-scoped RO connection
and returns one complete inline matrix regardless of size. C206 gets neither
SQL access nor a storage/file writer, and never invokes a CSV or delivery
shortcut. Keep the existing public method, request and reply types.

This is an alternative to the unpromoted @4 split-delivery work; it does not
promote, revise in place, or consume that proposal.

## Formal Identity

```lean
import C206


open FormalSpec Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic.Endpoint.Stage1 Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

def endpoint_identity : EndpointIdentity := ⟨.apiBackend, "invoke_tool", some .end_user_request⟩
def endpoint_id : String := "EP32"
```

## Formal Access

```lean
def access : Api.Access := CanonicalTool.backendAccess
```

## Formal Contract

```lean
def invoke_tool : Api.HttpContract access := CanonicalTool.invokeContract
```

## Formal Solution

```lean
@[endpoint]
def invoke_tool (context : CanonicalTool.Context) (input : InvokeRequest) (delegation : EndpointGrant)
    (ports : CanonicalTool.OwnerPorts) (trace : String) : InvocationReply :=
  CanonicalTool.invoke context input delegation ports trace
```
