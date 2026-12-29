---
atom_family: SPEC
atom_id: AN-S-5371
container:
  component: C206
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: archived
  version: 4
  updated_at: '2026-12-26T01:04:00+04:00'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5371@3
---

## Summary

invoke_tool — owner routing and Backend result split

## Purpose

Require the explicit selected Project and its existing C201 Ready binding before
selecting an owner. Preserve the C218 lifecycle routes and their owner-settled
effects. For `query_run`, C206 calls C221's declared owner interface and
receives the complete internal `json_matrix`; C221's database work remains
behind its C209 adapter path.

C206 has two distinct Backend method entries, without a delivery selector or a
stable external HTTP pathname. Both first run the same admitted owner execution.
The MCP entry measures the compact UTF-8 matrix payload, not an MCP envelope.
Below 4096 bytes it returns that matrix unchanged. At 4096 bytes or more, C206
chooses the filename and exact Project-relative destination
`.anechoic_tmp/query_results/<filename>.csv` and formats the complete matrix
as CSV text for UTF-8 delivery. C206 passes that exact path and the complete
content in one call to the private, selected-Project import declared by the
File Adapter. Only its confirmation of completed application matching
the request's Project, scope, exchange, and exact path permits exactly
`{"result_file":{"path":".anechoic_tmp/query_results/<filename>.csv","format":"csv"}}`.
The IWE entry returns the complete matrix regardless of size and has no C210
writer parameter or file effect. Invalid CSV preparation or a missing or
nonmatching confirmation is an explicit terminal delivery failure; no replay,
retry, rollback, export field, fallback, direct filesystem call, or database
passthrough is admitted. C207 is only a thin relay of the C206 MCP response. The IWE entry
does not release or qualify Console in Stage 1.

Both private Backend entries require the C201 scope receipt to match the
Backend binding, then call the same typed EP32 `invoke`. That route admits
exactly `atom_lifecycle_create_update_atom`, `atom_lifecycle_change_atom_status`,
and `query_run`, and retains its existing Project-readiness and owner checks.
The C218 branches preserve the correlated owner reply and settlement; neither
can enter the delivery split. For `query_run`, the existing C221 route checks
the execution basis and correlates the provider envelope with the selected
Project, scope, provider, endpoint, and exchange before the MCP entry can
measure a successful reply. Only the oversize query success can call the
private C210 import. IWE has no C210 import or write branch. Both entries
preserve typed failures and non-success owner replies without replay.

This Draft consumes C210's paired Draft contract, not the Active
`apply_file_effects` contract. C210 applies UTF-8 content without choosing a
filename or managing artifact lifetime. This paired Draft creates no public
endpoint or general C206 file-write grant and does not constitute adoption.

## Formal Identity

```lean
import C206

open FormalSpec Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic.Endpoint.Stage1 Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

def endpoint_identity : EndpointIdentity := ⟨.apiBackend, "invoke_tool", some .end_user_request⟩
def endpoint_id : String := "EP32"
```

## Formal Access

```lean
open FormalSpec Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

def access : Api.Access := releaseBackendAccess
```

## Formal Contract

```lean
open FormalSpec Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

def invoke_tool : Api.HttpContract access := releaseInvoke
```

## Formal Solution

```lean
import DraftC206SplitDeliveryIntegration
import DraftQueryDeliveryOwnership

open Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.DraftSplitDelivery

/-- Draft integration import pin:
`DraftC206SplitDeliveryIntegration.lean`
SHA-256 `fb0161cee283feaaca71a914949b739ca15852f818592cbab78f9eb2d0b4b8bd`. -/
def mcp_invoke := mcpMethod
def iwe_invoke := iweMethod

/-- Only C206 selects query-result delivery; only its MCP method uses the write edge. -/
def c206QueryDeliveryClaim : DraftQueryDeliveryOwnership.Claim .apiBackend where
  selects := [DraftQueryDeliveryOwnership.queryResultDelivery]
  uses := [DraftQueryDeliveryOwnership.exactWriteEdge]
  supplies := []

/-- Supply the relay and writer declarations extracted from their own Drafts. -/
def checkQueryDeliveryOwnership (relay : DraftQueryDeliveryOwnership.Claim .mcp)
    (writer : DraftQueryDeliveryOwnership.Claim .fileAdapter) : Except String Unit :=
  DraftQueryDeliveryOwnership.check relay c206QueryDeliveryClaim writer
```

## Formal Checks

```lean
import DraftC206SplitDeliveryIntegration

open Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.DraftSplitDelivery

#guard (4096 : Nat) == inlineBoundary
#guard BackendMethod.mcpInvoke != BackendMethod.iweInvoke
#check @mcpMethod -- C201 receipt, typed owner ports, and C210's private exact-write import
#check @iweMethod -- deliberately has no C210 writer parameter
#check @checkQueryDeliveryOwnership
```

The integration shares C201 receipt admission and the existing typed C218
and C221 owner routes between both methods. The MCP method alone uses C210's
typed exact-destination request, with the admitted scope and the checked query
reply's Project and exchange. It returns the CSV answer only on matching
completed-write confirmation. C206 supplies the literal `csv` format. IWE
returns owner replies unchanged and cannot select a writer or file result.
These checks do not prove compact UTF-8 measurement, complete CSV conversion,
C210 enforcement, or runtime behavior.
