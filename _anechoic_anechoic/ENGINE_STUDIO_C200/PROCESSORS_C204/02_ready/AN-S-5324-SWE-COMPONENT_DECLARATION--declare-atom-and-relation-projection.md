---
atom_family: SPEC
atom_id: AN-S-5324
container:
  component: C204
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5324@5
  - AN-S-5324@6
state:
  status: ready
  version: 7
  updated_at: '2026-12-30T16:01:48+00:00'
---
## Summary

Declare Atom and Relation Projection

## Purpose

Publish queryable Atoms, relations and findings in INT and MRT. C217 owns
publication on independently issued C209 authority. It receives the admitted
Project identity and root from C201, not from a staged carrier or watcher.
Do not call C211, write STG or create a staging generation.

Read the complete Markdown body as VARCHAR from the staged interval.
Perform section and fence interpretation in C217; keep repeated or
unexpected headings long enough for model diagnostics, without changing
STG. Retain file path and generation on every rejected verdict. A legacy
JSON section-map storage layout is not raw Markdown: refuse incompatible
layout on ordinary startup. A separately reviewed storage transition must
retain old interval history and recapture the current files; never infer
the original Markdown from section maps.

At ordinary startup C201 requests the exact confirmed foreground STG
generation. Check identity, selected DB, retained generation and installed
Model basis before dispatch. Publish that generation or refuse it. Record
the consumed generation in `atom_processor.ops_publication_commits` (AN-S-5931@2)
in the INT/MRT transaction; return the matching
identity, generation and native publication commit only after confirmation.
C201 uses this separate receipt for readiness.

On empty projection start from the pinned foreground snapshot. With a
retained cursor publish each pending generation through the foreground target
in order before confirming startup. Never discard retained intervals needed
by a pending publication. Read the issued generation with half-open interval
predicates in the same checked transaction. Persist intent as issued, then
commit an issued-to-dispatching compare-and-set before native publication.
Create one owner-local dispatch slot from that correlated confirmation in
the same serialized operation. Consume the slot before calling the writer,
including when the writer does not return a confirmed outcome. Readback of an existing dispatching marker
after restart gives no authority to send; require authoritative C209
settlement before another dispatch for the basis. Consume later durable generations
in order, without relying on events. Model mismatch refuses publication rather than silently rebuilding.
Full rebuild is an explicitly authorized private Runtime operation. Preserve
Component role, Layer and order; add no public tool or filesystem reads.

## Formal Identity

```lean
import StudioComponentIdentity
import C211ProjectionHandoff

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C217"
  parent := "C204"
  name := "Atom and Relation Projection"
  ordered := true
  layer := some 3
  viewpoint_whitelist := ["SWE"]
  order_number := some 4
  execution := some "In-Process"
```

## Formal Access

```lean
import C200
import C217
import EndpointAdmission

open Anechoic.Programmatic.Endpoint

def access : FormalSpec.Api.Access :=
  let ordinary := Anechoic.AtomPublication.access
  let startup := Anechoic.C217.StartupRefreshTask.access
  { ordinary with db := { ordinary.db with
    ro := (ordinary.db.ro ++ Anechoic.C217.StartupRefreshTask.inputTables ++
      ["atom_processor.ops_publication_commits"]).eraseDups
    rw := (ordinary.db.rw ++ startup.db.rw.filter (· != "atom_processor.ops_startup_reprojection") ++
      ["atom_processor.ops_publication_commits"]).eraseDups
    definitions := ordinary.db.definitions ++ [.table "atom_processor.ops_publication_commits"] } }
```

## Formal Contract

```lean
open Anechoic.Programmatic.Endpoint



def componentAPI := activeComponentInventory .atomProjection

def c217_admit_publication := Anechoic.Programmatic.C211ProjectionHandoff.admitTarget
def c217_claim_dispatch := Anechoic.Programmatic.C211ProjectionHandoff.claimDispatch
def c217_visible_at := Anechoic.Programmatic.C211ProjectionHandoff.visibleAt
def c217_publication_marker := Anechoic.Programmatic.C211ProjectionHandoff.markerFor
def c217_recover_publication := Anechoic.Programmatic.C211ProjectionHandoff.recoverPublication
```

## Formal Solution

The owner operation below retains the one slot inside the serialized
publication lane. The only native send is inside `runPublication`, after
consuming the slot created by that operation's confirmed claim. A later
invocation that finds the intent already dispatching only settles it from
retained C209 evidence. It cannot create another slot.

```lean
open Anechoic.Programmatic.C211ProjectionHandoff

def c217_publish_next (ports : PublicationPorts) (issued : PublicationRequest) :
    IO (Settlement PublicationReceipt) :=
  runPublication ports issued
```
