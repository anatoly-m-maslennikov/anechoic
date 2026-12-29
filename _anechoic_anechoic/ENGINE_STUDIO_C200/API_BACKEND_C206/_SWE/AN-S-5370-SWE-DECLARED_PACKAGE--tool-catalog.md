---
atom_family: SPEC
atom_id: AN-S-5370
container:
  component: C206
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: active
  version: 4
  updated_at: '2026-12-28T16:31:25Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5370@3
---

## Summary

tool_catalog

## Purpose

Require the exact authenticated selected Project and shipped Canonical Model.
Use the same admitted three-tool frontier as invocation. A missing, ambiguous
or partial route is an explicit failure, never an empty success or Current
fallback. No Project Ready/startup-evidence gate or write effect is present.

## Formal Identity

```lean
import C206


open FormalSpec Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic.Endpoint.Stage1 Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

def endpoint_identity : EndpointIdentity := ⟨.apiBackend, "tool_catalog", some .end_user_request⟩
def endpoint_id : String := "EP31"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := CanonicalTool.backendAccess
```

## Formal Contract

```lean
def tool_catalog : Api.HttpContract access := CanonicalTool.catalogContract
```

## Formal Solution

```lean
@[endpoint]
def tool_catalog (context : CanonicalTool.Context) (target : CatalogRequest) (trace : String) : GatewayReply Catalog :=
  CanonicalTool.readCatalog context target trace
```
