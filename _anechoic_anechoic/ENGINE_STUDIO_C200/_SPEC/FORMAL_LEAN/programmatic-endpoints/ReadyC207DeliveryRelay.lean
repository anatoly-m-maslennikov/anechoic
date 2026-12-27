import DraftC206SplitDeliveryIntegration
import Stage1McpContracts

/-! Ready-only C207 reply binding for AN-S-5378@4. The received envelope is
supplied by the MCP-facing Backend transport, not manufactured by the relay. -/
namespace Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.ReadyC207DeliveryRelay

open FormalSpec DraftSplitDelivery

inductive Failure where
  | backend (error : CallError GatewayFailure)
  | owner (response : { r : ReceivedOwnerReply // replyKind r.reply ≠ .succeeded })
  | delivery

def responseErrors : Api.TypedErrorOutput Response where
  Cause := Failure
  mapping := {
    encode := fun
      | .backend error => .backendFailure error
      | .owner owner => .unchangedOwnerReply owner.val
      | .delivery => .deliveryFailure
    decode := fun
      | .backendFailure error => some (.backend error)
      | .unchangedOwnerReply reply =>
        if failed : replyKind reply.reply ≠ .succeeded then some (.owner ⟨reply, failed⟩) else none
      | .deliveryFailure => some .delivery
      | .resultFile _ _ => none
    preserves_cause := by
      intro cause
      cases cause with
      | backend error => rfl
      | owner owner =>
        rcases owner with ⟨response, failed⟩
        simp [failed]
      | delivery => rfl }
  witness := .backend (.invalid_input "Invalid MCP release invocation")

/-- Retain the method, endpoint, call target, caller, and delegated-effects
metadata. Only the reply handoff is replaced by the actual C206 MCP type. -/
def contract : Api.McpContract mcp_access :=
  { mcp_invoke_contract with
    output := Response
    typed_errors := responseErrors
    traits := []
    calls := [{ target := ⟨"C206", backend_invoke_contract.input.endpoint⟩,
                request := InvokeRequest, reply := Response }] }

def solutionType (spec : Api.McpContract mcp_access) : Type :=
  McpBackendTarget → spec.input.parameters → String → String →
    (InvokeRequest → BackendObservation Response) → spec.output

def relay (target : McpBackendTarget) (request : McpRequest) (exchange trace : String)
    (send : InvokeRequest → BackendObservation Response) : Response :=
  if !request.context.valid || exchange.trimAscii.isEmpty || !target.matches request.context ||
      !requiredNames.contains request.name then
    .backendFailure (.invalid_input "Invalid MCP release invocation")
  else
    (send (to_backend_invocation target request exchange)).deliver
      (fun receipt => receipt.accept request.context exchange)
      (.backendFailure (.internal_error .transport_unavailable trace))
      (.backendFailure (.internal_error (.outcome_unknown exchange) trace))

end Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.ReadyC207DeliveryRelay
