---
atom_family: SPEC
atom_id: AN-S-5382
container:
  component: C221
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: active
  version: 8
  updated_at: '2026-12-28T16:31:25Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5382@6
---

## Summary

query_run

## Purpose

Run exactly one DuckDB-parsed read-only SELECT, including WITH, on the exact
selected Project database through C221's existing C209 scoped read handle.
Establish or verify the C221 RO handle as normal owner operation: bind exact
Project/runtime/instance, database/storage and credential, then match the SQL
and exchange and check the actual observation. No Ready, startup attestation
or data-publication pin is required. Do not widen the adapter's existing RO
policy or permit C206/C207 to acquire a handle.

Return the complete inline `json_matrix` also above 4 KiB; retain explicit SQL,
representability and unknown-settlement failures. No result retention, paging,
export, CSV, filesystem effect or retry. This is an alternative to the
unpromoted @7 adaptive-delivery draft.

## Formal Identity

```lean
import C221

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic.Endpoint.ReleaseQuery

def endpoint_identity : EndpointIdentity := ⟨.workbench, "query_run", some .end_user_request⟩
def endpoint_id : String := "EP40"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := c221Access
```

## Formal Contract

```lean
/- `queryOwner` retains the admitted inline `json_matrix` shape and its
   explicit delivery or settlement failures; it has no byte-limit model. -/
def query_run : FormalSpec.Api.ApcContract access := queryOwner
```

## Formal Solution

```lean
@[endpoint]
def query_run := Stage1.CanonicalTool.solveQueryOwner

example : Stage1.CanonicalTool.QueryReadBinding → Stage1.CanonicalTool.NativeRead →
    (DatabaseCall → Option Stage1.CanonicalTool.NativeQueryReply) → String →
    Contract.query_run.input.parameters → Contract.query_run.output := query_run
```
