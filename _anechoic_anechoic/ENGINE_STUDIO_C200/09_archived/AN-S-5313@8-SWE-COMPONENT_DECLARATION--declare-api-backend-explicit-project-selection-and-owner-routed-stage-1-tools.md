---
atom_family: SPEC
atom_id: AN-S-5313
container:
  component: C200
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: archived
  version: 8
  updated_at: '2026-12-26T00:00:00Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5313@7
---

## Summary

Declare API Backend — explicit Project selection and owner-routed Stage 1 tools

## Purpose

C206 is a resident request process. Each catalog or invocation names
an explicit Project selection; the existing C201 readiness boundary must report
the selected binding Ready before C206 exposes its catalog or routes a tool.

The Stage 1 public frontier is exactly three tools: C218 owns
`atom_lifecycle_create_update_atom` and `atom_lifecycle_change_atom_status`; C221
owns `query_run`. C206 routes each only through its declared owner interface.
It preserves the selected Project receipt, request exchange, typed response, and
owner settlement rather than synthesizing a replacement response. C206 does not
own a database, filesystem, background queue, watcher, startup, or cutover.
The Console is outside this Draft and no new public feature is introduced.

C221 `query_run` returns the complete internal matrix through its admitted
C209 read path. C206 has two distinct Backend method entries, without a client
delivery selector or a guessed external HTTP pathname. Both bind the existing
typed selected query to a private C201 scope receipt: it must match the actual
selected Project receipt and the C201 readiness predicate. Both preserve the
correlated terminal owner outcome, including explicit failure. Only a success
checked for selected Project, scope, provider, endpoint, and exchange can
enter the MCP delivery split.

The MCP entry measures the compact UTF-8 matrix: below 4096 bytes it returns
the unchanged owner reply; at 4096 bytes or more C206 prepares the complete
CSV, chooses the exact Project-relative filename, and invokes the private
C210 exact UTF-8 write import once for the path under
`.anechoic_tmp/query_results/<filename>.csv`, and returns exactly
`{"result_file":{"path":".anechoic_tmp/query_results/<filename>.csv","format":"csv"}}`
only after C210 confirms a completed write for the matching scope, Project,
exchange, and exact path. C206 supplies the CSV format in the reply. A missing or nonmatching receipt is terminal. The IWE entry always
returns the same successful owner reply unchanged, regardless of size, and has
no writer parameter or file effect; it admits no fallback, reset, or replay.
It does not release or qualify Console in Stage 1. C206 has no direct
filesystem or database access: file work is only through C210 and database work
is only through adapters (apart from start/open). C207 is a thin relay of the
Backend MCP response. C218 lifecycle effects remain delegated through their
declared owner interfaces.

## Formal Identity

```lean
import StudioComponentIdentity

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C206"
  parent := "C200"
  name := "API Backend"
  ordered := true
  layer := some 2
  viewpoint_whitelist := ["SWE"]
  order_number := some 6
  execution := some "Process"
```

## Formal Access

```lean
import C206

open FormalSpec Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

def access : Api.Access := releaseBackendAccess
```

## Formal Contract

```lean
import DraftC206SplitDeliveryIntegration

open FormalSpec Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate
open Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.DraftSplitDelivery

def process_lifecycle_role : String := "resident_request"

def releaseEndpoints : List (Api.ApcContract access) :=
  [releaseCatalog.toApcContract, releaseInvoke.toApcContract, releaseHealth.toApcContract]

/-- Draft method identities only: they deliberately do not fix public HTTP paths. -/
def draftInvokeMethodEntries : List BackendMethod := [.mcpInvoke, .iweInvoke]
```

## Formal Checks

```lean
import DraftC206SplitDeliveryIntegration
import ReleaseGatewayPeerChecks
import ServiceRoutingChecks

namespace Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

open DraftSplitDelivery

#guard requiredNames == [atom_lifecycle_create_update_atom.name,
  atom_lifecycle_change_atom_status.name, queryRun.name]
#guard (publicTools.filter admitsTool).map (·.publicName) == requiredNames
#guard releaseBackendAccess.imports.isEmpty
#guard releaseInvoke.calls.map (·.target) == [⟨"C201", "project_readiness"⟩,
  ⟨"C218", atom_lifecycle_create_update_atom.name⟩,
  ⟨"C218", atom_lifecycle_change_atom_status.name⟩, ⟨"C221", queryRun.name⟩]
#guard releaseInvoke.side_effects.declared.isEmpty
#guard releaseInvoke.delegated_effects == [.write_files]
#guard acceptsRoot sharedProject (some "/a") && !acceptsRoot sharedProject none
#guard draftInvokeMethodEntries == [.mcpInvoke, .iweInvoke]
#guard BackendMethod.mcpInvoke != BackendMethod.iweInvoke

end Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate
```

The checks prove the current declared three-tool frontier, explicit
selected-root admission, C201 readiness call declaration, declared owner call
targets, C206's absence of direct imports and declared effects, and the two
unpromoted method identities. The Draft integration is pinned to
`DraftC206SplitDeliveryIntegration.lean` SHA-256
`fb0161cee283feaaca71a914949b739ca15852f818592cbab78f9eb2d0b4b8bd`.

The Ready File Adapter declaration supplies the narrow import for the
MCP-facing Backend method. Active `apply_file_effects` is unchanged. Promotion requires
reviewed defining-import evidence without a general file-edit grant. Runtime implementation, C207 relay behavior, queues,
watchers, startup, and cutover remain evidence gaps.
