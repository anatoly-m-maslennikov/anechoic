import ReleaseBackendContracts
import DraftC210ExactUtf8Write

/-! Ready-only C206 owner routing and MCP query delivery for AN-S-5371@4
and AN-S-5313@8. This does not alter the Active release contracts. -/
namespace Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.DraftSplitDelivery

open FormalSpec

abbrev inlineBoundary : Nat := 4096
abbrev resultDirectory : String := ".anechoic_tmp/query_results/"

/-- Backend method identities, deliberately not public HTTP paths. -/
inductive BackendMethod where
  | mcpInvoke
  | iweInvoke
  deriving DecidableEq

/-- Private C206 projection of the C201 readiness result plus its selected
Project receipt.  It does not add a C201 endpoint or a public capability. -/
structure C201ScopeReceipt where
  scope : Scope
  project : ProjectReceipt
  ready : Bool
  deriving DecidableEq

/-- Both entries require the C201 receipt to match the Backend binding before
using the existing EP32 dispatch and owner reply checks. -/
private def invokeReady (context : BackendContext) (input : InvokeRequest) (delegation : EndpointGrant)
    (receipt : C201ScopeReceipt) (ports : OwnerPorts) (trace : String) : InvocationReply :=
  if receipt.ready && receipt.scope == context.access.binding.scope &&
      receipt.project == context.access.binding.receipt then
    invoke context input delegation ports trace
  else .failed (.internal_error .route_unavailable trace)

inductive Response where
  | unchangedOwnerReply (reply : ReceivedOwnerReply)
  | resultFile (path : String) (format : String)
  | backendFailure (error : CallError GatewayFailure)
  | deliveryFailure

/-- C206 chooses a single filename stem and supplies the full path, never a
folder or a suffix from which C210 chooses a different destination. -/
private def csvDestination (stem : String) : Option String :=
  if stem.isEmpty || stem.contains '/' || stem.contains '\\' || stem.contains (Char.ofNat 0) then none
  else some (resultDirectory ++ stem ++ ".csv")

/-- MCP uses the same typed route as IWE. Only a correlated, successful
query_run can reach byte measurement, CSV preparation, or the C210 writer. -/
def mcpMethod (context : BackendContext) (input : InvokeRequest) (delegation : EndpointGrant)
    (c201 : C201ScopeReceipt) (ports : OwnerPorts) (writer : DraftC210ExactUtf8Write.Import)
    (filenameStem : String) (compactUtf8Bytes : ReceivedOwnerReply → Nat)
    (completeCsv : ReceivedOwnerReply → Option String) (trace : String) : Response :=
  match invokeReady context input delegation c201 ports trace with
  | .failed error => .backendFailure error
  | .terminal reply =>
    if input.request.name != queryRun.name || replyKind reply.reply != .succeeded ||
        compactUtf8Bytes reply < inlineBoundary then
      .unchangedOwnerReply reply
    else
      match csvDestination filenameStem, completeCsv reply with
      | some path, some content =>
        let request : DraftC210ExactUtf8Write.Request :=
          ⟨c201.scope, reply.project, reply.exchangeId, path, content⟩
        match writer.write request with
        | some confirmation => if confirmation.matches request then
            .resultFile request.relativePath "csv"
          else .deliveryFailure
        | none => .deliveryFailure
      | _, _ => .deliveryFailure

/-- IWE preserves the typed owner's terminal reply or failure unchanged and
has no writer input, file branch, or replay/fallback/reset transition. -/
def iweMethod (context : BackendContext) (input : InvokeRequest) (delegation : EndpointGrant)
    (c201 : C201ScopeReceipt) (ports : OwnerPorts) (trace : String) : Response :=
  match invokeReady context input delegation c201 ports trace with
  | .terminal reply => .unchangedOwnerReply reply
  | .failed error => .backendFailure error

#check @mcpMethod
#check @iweMethod
#guard (4096 : Nat) == inlineBoundary
#guard BackendMethod.mcpInvoke != BackendMethod.iweInvoke

end Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.DraftSplitDelivery
