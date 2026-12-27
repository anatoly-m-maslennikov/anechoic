---
atom_family: SPEC
atom_id: AN-S-5317
container:
  component: C200
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: ready
  version: 6
  updated_at: '2026-12-26T01:04:00+04:00'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5317@5
---

## Summary

Declare File Adapter

## Purpose

Give Components one interface for reading and changing files. This revision
leaves the component identity, access, and endpoint inventory unchanged. It
declares one private C210 import for C206 MCP query-result delivery; it neither
exposes a public endpoint nor grants C206 access to `apply_file_effects` or any
other file operation.

C206 selects the exact Project-relative file path and provides the complete
text. Through the private C206 import, C210 reuses the existing admitted
Ready binding for the selected Project, with no separate write binding.
The write is confined to that Project's `.anechoic_tmp/query_results/`.
Request fields correlate the write to the binding; they cannot select a
different Project or expand that directory. C210 rejects any path outside
the fixed directory, including absolute or
traversing paths and symlink escapes. It applies all supplied text as UTF-8,
without changing the content, at that exact destination. It does not substitute
a path or overwrite an existing destination. Only a completed write confirms
the same Project, scope, exchange, and exact relative path. Refusal, failure,
or uncertainty returns no confirmation. The operation does not choose a name,
interpret CSV, manage file lifetime, replay, retry, or roll back the request.

## Formal Identity

```lean
import StudioComponentIdentity

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C210"
  parent := "C200"
  name := "File Adapter"
  ordered := true
  layer := some 2
  viewpoint_whitelist := ["SWE"]
  order_number := some 9
  execution := some "In-Process"
```

## Formal Access

```lean
import C200
import Manifest
import CompleteInventory

open Anechoic.Programmatic.Endpoint

def access := (Anechoic.Programmatic.manifest .fileAdapter).contract.access
```

## Formal Contract

```lean
import DraftC210ExactUtf8Write
import DraftQueryDeliveryOwnership

open Anechoic.Programmatic.Endpoint

def componentAPI := activeComponentInventory .fileAdapter

/-- Private C210 import for the C206 MCP query delivery only; deliberately
outside the endpoint inventory and not an EndpointGrant.
DraftC210ExactUtf8Write.lean SHA-256
`be1361e5c1514cd4ff9d2c1fa1db3618d948f69981469ed35dfef9ff6e805a0e`. -/
def c206ExactUtf8WriteImport : Type := DraftC210ExactUtf8Write.Import

/-- C210 supplies only the private exact-destination write edge; it selects no delivery. -/
def c210QueryDeliveryClaim : DraftQueryDeliveryOwnership.Claim .fileAdapter where
  selects := []
  uses := []
  supplies := [DraftQueryDeliveryOwnership.exactWriteEdge]
```

The import defines the request, success confirmation, and exact correlation
check. It does not prove placement, UTF-8 encoding, completion, or runtime
caller and Project confinement.
