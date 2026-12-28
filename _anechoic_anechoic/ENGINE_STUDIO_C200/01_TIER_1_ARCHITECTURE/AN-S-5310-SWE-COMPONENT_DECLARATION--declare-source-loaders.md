---
atom_family: SPEC
atom_id: AN-S-5310
container:
  component: C200
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: active
  version: 6
  updated_at: '2026-12-26T00:26:54Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5310@5
---

## Summary

Declare Source Loaders

## Purpose

Group the child source loaders. Source Loaders does not run code, dispatch
calls, or own endpoint contracts. ANECHOIC Loader owns `start_loaders` and
`stop_loaders`; Engine Runtime calls those endpoints directly.

## Formal Identity

```lean
import StudioComponentIdentity

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C203"
  parent := "C200"
  name := "Source Loaders"
  ordered := true
  layer := some 2
  viewpoint_whitelist := ["SWE"]
  order_number := some 3
  execution := some "In-Process"
```

## Formal Access

```lean
import C200
import ComponentContracts

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def access := (manifest .sourceLoaders).contract.access
```

## Formal Contract

```lean
def component_api := componentContract .sourceLoaders
```
