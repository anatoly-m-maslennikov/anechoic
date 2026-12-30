---
atom_family: SPEC
atom_id: AN-S-5314
container:
  component: C200
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5314@6
  - AN-S-5314@7
  - AN-S-5314@8
state:
  status: active
  version: 9
  updated_at: '2026-12-29T17:41:46+00:00'
---
## Summary

Declare MCP

## Purpose

Give agents access to the Studio's admitted tools through MCP. Completing a
request or closing a session does not stop this resident request process.
The Beta Local Release tool frontier is exactly the two existing C218
lifecycle tools and C221's `query_run`, selected and forwarded through C206.
MCP's calls and imports do not widen. C206 forwards inline queries and
only delegates lifecycle file effects; MCP must not call C221 or C218 directly.
The Console remains outside this release.

C207 serves public Streamable HTTP MCP at
`http://<ip>:<port>/anechoic/mcp?project_folder=<absolute-project-folder>&session_id=<client-session-id>`
for GET, POST, and DELETE. Percent-encode both query values as UTF-8. Require
exactly one `project_folder` and one nonempty `session_id`. Refuse malformed
percent encoding or UTF-8, duplicate or extra keys, and control characters.
Reject relative paths, dot segments and noncanonical aliases. `project_folder`
is the full canonical absolute path on the client host, not the mount
path seen inside Studio (unless the two are identical). Do not accept a
`root` or `instance` query key, context headers as a selector, or a public
bearer credential as a requirement or fallback. `/mcp` is not supported.

C201 reads an explicit one-to-one association of host Project folders to
enabled Runtime roots from trusted launch inputs. Validate it before Project
startup; refuse missing, duplicate, ambiguous or unenrolled rows. Publish no
routing credential to clients. Give C207 only the private association from
each host folder to the matching admitted Project binding for this launch.
C207 selects by exact decoded host-folder match; do not discover, resolve
aliases, or open client-supplied paths. It uses the selected private binding
for existing C206 catalog and invocation relays, not a credential or Runtime
instance supplied by a client. The internal C206/C201 owner and exchange
checks remain in force. No Current fallback or replay of uncertain calls.

A Pi or Codex session ID is correlation, not authentication. Keep the MCP
transport session and bind its Project-folder/session-ID pair from
initialization without allowing later GET, POST or DELETE to switch the pair.
An invalid, missing or unknown selection does not start a transport session
or dispatch tools. Preserve MCP methods, result formats, health and tool
arguments. Retain trusted local publication only; do not expose a bearer-free
write endpoint to an untrusted network.

## Formal Identity

```lean
import StudioComponentIdentity

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C207"
  parent := "C200"
  name := "MCP"
  ordered := true
  layer := some 2
  viewpoint_whitelist := ["SWE"]
  order_number := some 7
  execution := some "Process"
```

## Formal Access

```lean
import C207

open FormalSpec Anechoic.Programmatic.Endpoint.Stage1

def access : Api.Access := mcp_access
```

## Formal Contract

```lean
open FormalSpec Anechoic.Programmatic.Endpoint.Stage1 Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

def process_lifecycle_role : String := "resident_request"

def releaseEndpoints (binding : Api.IpcBinding) : List (Api.ApcContract access) :=
  [releaseMcpCatalog.toApcContract, releaseMcpInvoke.toApcContract, (mcp_health_contract binding).toApcContract]

-- These decoded values are checked only after strict public query parsing.
structure HostFolderBinding where
  folder : String
  target : McpBackendTarget

def hostSelectorValid (selector : McpContext) : Bool :=
  selector.valid && selector.project_folder.startsWith "/" &&
    (selector.project_folder == "/" ||
      ((selector.project_folder.splitOn "/").drop 1).all
        (fun part => !part.isEmpty && part != "." && part != ".."))

def bindHostSelector (bindings : List HostFolderBinding) (publicSelector : McpContext) :
    Option (McpBackendTarget × McpContext) := do
  if !hostSelectorValid publicSelector then none else
    let [selected] := bindings.filter (fun row => row.folder == publicSelector.project_folder) | none
    let mount ← selected.target.catalog_request.project_root
    let privateSelector : McpContext := ⟨mount, publicSelector.session_id⟩
    if selected.target.matches privateSelector then some (selected.target, privateSelector) else none

def sameTransportSelection (established requested : McpContext) : Bool :=
  established == requested

def listHostTools (bindings : List HostFolderBinding) (selector : McpContext)
    (exchange trace : String) (read : CatalogRequest → BackendObservation (GatewayReply Catalog)) :
    GatewayReply (List Anechoic.Programmatic.Endpoint.FormalToolDescriptor) :=
  match bindHostSelector bindings selector with
  | none => .error (.invalid_input "Invalid MCP Project target")
  | some (target, privateSelector) => listTools target privateSelector exchange trace read

def callHostTool (bindings : List HostFolderBinding) (request : McpRequest)
    (exchange trace : String) (send : InvokeRequest → BackendObservation InvocationReply) : InvocationReply :=
  match bindHostSelector bindings request.context with
  | none => .failed (.invalid_input "Invalid MCP Project target")
  | some (target, privateSelector) => callTool target { request with context := privateSelector } exchange trace send

private def ownerA : HostFolderBinding :=
  ⟨"/host/Project A", ⟨⟨some "/project", "instance-a"⟩, none⟩⟩
private def ownerB : HostFolderBinding :=
  ⟨"/host/Project B", ⟨⟨some "/peer", "instance-b"⟩, none⟩⟩
private def selectionA : McpContext := ⟨ownerA.folder, "client"⟩
private def selectionB : McpContext := ⟨ownerB.folder, "client"⟩

#guard !(ownerA.target.matches selectionA)
#guard ((bindHostSelector [ownerA, ownerB] selectionA).map
  (fun (target, context) => (target.catalog_request.instance_id, context))) ==
    some ("instance-a", ⟨"/project", "client"⟩)
#guard ((bindHostSelector [ownerA, ownerB] selectionB).map
  (fun (target, context) => (target.catalog_request.instance_id, context))) ==
    some ("instance-b", ⟨"/peer", "client"⟩)
#guard (bindHostSelector [ownerA, ownerA] selectionA).isNone
#guard (bindHostSelector [ownerA, ownerB] ⟨"/project", "client"⟩).isNone
#guard (bindHostSelector [ownerA, ownerB] ⟨"/host/./Project A", "client"⟩).isNone
#guard (bindHostSelector [ownerA, ownerB] ⟨ownerA.folder, " "⟩).isNone
#guard sameTransportSelection selectionA selectionA
#guard !sameTransportSelection selectionA selectionB
#guard !sameTransportSelection selectionA ⟨ownerA.folder, "another client"⟩
```
