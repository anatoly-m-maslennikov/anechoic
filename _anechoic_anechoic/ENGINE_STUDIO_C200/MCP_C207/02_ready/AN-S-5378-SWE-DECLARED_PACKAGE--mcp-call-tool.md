---
atom_family: SPEC
atom_id: AN-S-5378
container:
  component: C207
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: ready
  version: 4
  updated_at: '2026-12-25T19:00:43Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5378@3
---

## Summary

mcp_call_tool

## Purpose

Forward one admitted invocation to the MCP-facing Backend method, preserving
selected Project, session, and exchange correlation. Accept only a received
Backend envelope matching all three; do not fill in correlation from the
request. Relay the Backend response unchanged: an owner reply (including the
inline matrix or an owner failure), a CSV path and format reference, a Backend
failure, or a delivery failure. Reject invalid invocations before sending;
report a transport failure when not dispatched, and an unknown outcome for a
lost or mismatched reply.
C206 chooses query result delivery; C207 does not measure the matrix, choose
a path, serialize CSV, call C210, or retry the invocation. The public tool
inventory and MCP method are unchanged.

## Formal Identity

```lean
import C207
import ReadyC207DeliveryRelay
import DraftQueryDeliveryOwnership

open FormalSpec Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic.Endpoint.Stage1 Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

def endpoint_identity : EndpointIdentity := ⟨.mcp, "mcp_call_tool", some .end_user_request⟩
def endpoint_id : String := "EP35"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := mcp_access
```

## Formal Contract

```lean
def mcp_call_tool : Api.McpContract access := ReadyC207DeliveryRelay.contract
```

## Formal Solution

```lean
/-- Relay only: no delivery selection and no private C210 write edge. -/
def c207QueryDeliveryClaim : DraftQueryDeliveryOwnership.Claim .mcp where
  selects := []
  uses := []
  supplies := []

@[endpoint]
def mcp_call_tool (target : McpBackendTarget) (request : McpRequest) (exchange_id trace : String)
    (send : InvokeRequest → BackendObservation DraftSplitDelivery.Response) : DraftSplitDelivery.Response :=
  ReadyC207DeliveryRelay.relay target request exchange_id trace send
```

Ready relay import pin: `ReadyC207DeliveryRelay.lean`, SHA-256
`8e64573c038137ea6428b5b8fb479809cfb2630ae97aa7a926340c16ce86e5a8`.
Its reply type is the `DraftC206SplitDeliveryIntegration.lean` response pinned
by the Ready Backend contract; the send port binds to its `mcp_invoke`,
not `iwe_invoke` or the legacy invocation solution.

## Formal Checks

```lean
example : ReadyC207DeliveryRelay.solutionType Contract.mcp_call_tool := mcp_call_tool
example : (endpointBase% Contract.mcp_call_tool).output = DraftSplitDelivery.Response := rfl
example : Contract.mcp_call_tool.method = "tools/call" := rfl
example : Contract.mcp_call_tool.calls =
    [{ target := ⟨"C206", backend_invoke_contract.input.endpoint⟩,
       request := InvokeRequest, reply := DraftSplitDelivery.Response }] := rfl
```
