---
atom_family: SPEC
atom_id: AN-S-5354
container:
  component: C204
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: active
  version: 5
  updated_at: '2026-12-28T23:41:32Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5354@4
---

## Summary

prepare_schema

## Purpose

Apply one component's fixed Table DDL and View DDL declarations on the
selected Project database. The shared Schema Setup library executes declared
definitions but never becomes their owner. C209 and C210 retain their identities.

A schema request identifies one owner, the exact installed catalog basis,
the issued owner-scoped writer and the selected Project database. Require the
complete roster for the selected image, with unique qualified object names
and matching owner, kind and CREATE target. Reject mixed owners, duplicate
names, a foreign writer or an altered catalog before dispatch.

For a regular Canon image that registers read views, install them after owner
tables and after the committed setup of any referenced upstream tables. Never
install a dependency under the view owner's grant. Verify the reflected
native definition by object kind inside the same transaction. Correlate the
receipt to the exact tables and views and retain unknown settlement without
retry. An explicitly selected table-only image remains table-only; missing
objects in a view-bearing image do not fall back to that roster.

C211 and C217 retain their fixed startup tables. Model-dependent projection
objects belong to C217 and are not installed by Schema Setup. Regular Canon
objects belong to C213, C214 or C215 individually. Carry the
exact Active table declaration inputs for all three regular owners in the
Stage 1 image. Shipping declarations neither changes the bootstrap roster nor
authorizes installation under the bootstrap writer; install regular catalogs
only through their owning setup steps.

### Model-dependent projection setup (review)

The fixed roster supplies the C211 attempt and validity tables and C217's
physical parsed-Atom, parsed-Relation and issue tables and its exact
startup reprojection completion table. Install that fixed table only in
fresh C217 setup. Retained startup checks its exact definition; it never
creates, repairs or migrates it. Unchanged startup writes no completion
row. The C217 task alone writes one when the startup Model changes. On cold start C217
verifies and installs only its generated physical `mrt_atoms` table and
`mrt_current_hashes` view after those fixed dependencies and before the
first staging transaction. Bind the exact C213-generated SQL and layout to
the installed Model and Templates. The maintenance SQL is an explicit step
inside the staging transaction, not a catalog object or trigger. Neither
installation nor ordinary SQL execution runs Lean.

On reopen C217 verifies the retained physical table and view by qualified
name, kind and normalized native definition; do not use catalog OIDs as
persistent identity or recreate matching objects. On confirmed Model change
C217 keeps any identical physical definitions, changes only what is required
and reprojects the retained set before the new basis can serve. The Formal
blocks below cover the fixed catalog contract, not the effective-Model
projection handoff.

## Formal Identity

```lean
import C204

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Foreground Anechoic.SchemaInstallation

def endpoint_identity : EndpointIdentity := ⟨.processors, "prepare_schema", some .runtime_start_stop⟩
def endpoint_id : String := "EP24"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := Anechoic.SchemaInstallation.Owned.access
```

## Formal Contract

```lean
def prepare_schema (binding : FormalSpec.Api.IpcBinding) : FormalSpec.Api.IpcContract access := Anechoic.SchemaInstallation.Owned.contract binding
```

## Formal Solution

```lean
open Anechoic.LocalDatabase (CommitReceipt DatabaseReply TransactionRequest)
open Anechoic.SchemaInstallation.Owned (CatalogMode PrepareOwned PreparedOwner TrustedCaller)

@[endpoint]
def prepare_schema (mode : CatalogMode) (database : ProjectDatabase) (trusted : TrustedCaller)
    (installed : InstalledCatalog) (commit : TransactionRequest → DatabaseReply CommitReceipt)
    (trace : String) (request : PrepareOwned) : PipelineReply PreparedOwner :=
  Anechoic.SchemaInstallation.Owned.prepareFor mode database trusted installed commit trace request
```
