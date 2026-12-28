---
atom_family: SPEC
atom_id: AN-S-5307
container:
  component: C00
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: active
  version: 7
  updated_at: '2026-12-27T17:54:35Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5307@6
---
## Summary

Declare ENGINE_STUDIO

## Purpose

Run the Project workflow from source files to queryable data and lifecycle tools.

`ENGINE_STUDIO` is the Project's root Component for the Studio runtime. It
retains Component identity `C200` and is a child of `C00`, not Engine Studio
(`C14`). For the Stage 1 local release it is a grouping folder, with no direct
executable files, endpoints, or wrapper. The Formal API below describes the
Component tree; it does not define a direct startup endpoint.

The container starts Engine Runtime (`C201`) directly. Engine Runtime owns
ordered startup and supervision: start the shared DB Server, then the resident
Loader; settle foreground startup and bind the tools for each enabled Project;
then start the shared Backend and MCP services in that order. The child
Components retain their own defining entries and operation ownership.

## Formal Identity

```lean
import Lean

open Lean

def componentIdentity : Lean.Json := json% {
  "id": "C200",
  "name": "ENGINE_STUDIO",
  "parent": "C00",
  "parameters": {
    "order": {"ordered": false},
    "execution": "Multi-Process",
    "runtime_role": "Root Runtime"
  }
}

def componentPlacement : Lean.Json := json% {
  "component_id": "C200",
  "name": "ENGINE_STUDIO",
  "layer": 4,
  "viewpoint_whitelist": ["SWE"]
}
```

## Formal Access

```lean
import C200
import EndpointAdmission

open Anechoic.Programmatic.Endpoint

def access := (Anechoic.Programmatic.manifest .studio).contract.access
```

## Formal Contract

```lean
open Anechoic.Programmatic.Endpoint

def componentAPI := activeComponentInventory .studio
def admitted_api := activeEndpoints
```
