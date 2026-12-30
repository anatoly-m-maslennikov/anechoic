---
atom_family: SPEC
atom_id: AN-S-5939
container:
  component: C200
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: active
  version: 1
  updated_at: '2026-12-30T12:58:12+00:00'
---
## Summary

Declare the Pi host adapter

## Purpose

C236 owns the Pi host hook. Keep Pi's existing MCP registrations. For a configured Streamable HTTP URL containing `anechoic`, attach Pi's current launch folder and actual session ID to every MCP request. Do not supply a URL, host, port, folder, or ID through separate hook configuration. Studio admits the selected Project. Leave other MCP servers and Codex unchanged.

## Formal Identity

```lean
import StudioComponentIdentity

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C236"
  parent := "C200"
  name := "PI_HOOK"
  ordered := false
  layer := none
  viewpoint_whitelist := ["SWE"]
```

## Formal Access

```lean
import EndpointAccess

def access : FormalSpec.Api.Access := {}
```

## Formal Contract

```lean
def piHookSource : String := "ENGINE_STUDIO_C200/HOST_ADAPTERS/PI_HOOK"
def piMcpUrlMarker : String := "anechoic"
def studioMcpPath : String := "/anechoic/mcp"
def piMcpSelectorKeys : List String := ["project_folder", "session_id"]
def piHookInStudioImage : Bool := false

#guard piMcpSelectorKeys.length == 2 && !piHookInStudioImage
```