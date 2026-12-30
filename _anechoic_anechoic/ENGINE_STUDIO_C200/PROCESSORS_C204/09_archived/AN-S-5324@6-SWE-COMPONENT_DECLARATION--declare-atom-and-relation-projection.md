---
atom_family: SPEC
atom_id: AN-S-5324
container:
  component: C204
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: archived
  version: 6
  updated_at: '2026-12-28T23:41:32Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5324@5
---

## Summary

Declare Atom and Relation Projection

## Purpose

Publish queryable Atoms, relations, and associated findings. Ordinary
atomic projection remains in-process SQL inside C211 staging. For the
changed-Model startup branch only, a C217-owned one-shot startup task
runs on the selected Project database, on its independently issued C209
authority. It settles one exact retained-generation refresh and exits;
it has no resident listener or tool. C217 owns the fixed startup
completion table and writes the matching row in the same transaction as
the checked INT/MRT rebuild. It never creates a staging generation or
reruns the loader. The task does not provide another ordinary publication
entry, grant dispatch to the separate-publication comparison, or change
the existing Component role, Layer, or sibling Order. C201 launches the
private short-lived startup task CLI host with one issued invocation;
the host has no database authority of its own and no listener. The C217
unit, in that host, receives only its independently issued C209 writer.

## Formal Identity

```lean
import StudioComponentIdentity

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
    ro := (ordinary.db.ro ++ Anechoic.C217.StartupRefreshTask.inputTables).eraseDups
    rw := (ordinary.db.rw ++ startup.db.rw).eraseDups
    definitions := ordinary.db.definitions ++ [.table "atom_processor.ops_startup_reprojection"] } }
```

## Formal Contract

```lean
open Anechoic.Programmatic.Endpoint



def componentAPI := activeComponentInventory .atomProjection

def startup_refresh_contract := Anechoic.C217.StartupRefreshTask.contract
def startup_refresh_task_host := Anechoic.C217.StartupRefreshTask.taskHost
```
