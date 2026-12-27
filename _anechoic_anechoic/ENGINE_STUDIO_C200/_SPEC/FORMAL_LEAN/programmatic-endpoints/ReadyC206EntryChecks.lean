-- Appended to the Ready EP32 declaration; the two method names are not HTTP endpoints.
open FormalSpec Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic.Endpoint.Stage1 Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate
open Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.DraftSplitDelivery

example : endpoint_identity.key = ⟨.apiBackend, "invoke_tool"⟩ ∧
    Contract.invoke_tool.input.endpoint = endpoint_identity.name := ⟨rfl, rfl⟩

-- EP32 still declares one HTTP contract. Neither internal method claims its
-- public name or enters the Active single-Solution registry.
run_cmd do
  let env ← Lean.getEnv
  if env.constants.map₂.toList.any (fun (name, _) =>
      FormalSpec.endpoint_attribute.hasTag env name ||
      name.getString! == "entrySolution" || name == `ReadyC206Entry.invoke_tool) then
    throwError "Ready EP32 must use the checked MCP and IWE methods, not a public Solution alias"

def expectedMcpType := BackendContext → Contract.invoke_tool.input.parameters → EndpointGrant →
  C201ScopeReceipt → OwnerPorts → DraftC210ExactUtf8Write.Import → String →
  (ReceivedOwnerReply → Nat) → (ReceivedOwnerReply → Option String) → String → Response

def expectedIweType := BackendContext → Contract.invoke_tool.input.parameters → EndpointGrant →
  C201ScopeReceipt → OwnerPorts → String → Response

run_cmd do
  FormalSpec.check_exact_solution_type ``mcp_invoke ``expectedMcpType
  FormalSpec.check_exact_solution_type ``iwe_invoke ``expectedIweType

example : mcp_invoke = mcpMethod ∧ iwe_invoke = iweMethod := ⟨rfl, rfl⟩

private def delivered : InvocationReply → Response
  | .terminal reply => .unchangedOwnerReply reply
  | .failed error => .backendFailure error

private theorem lifecycle_is_not_query {name : String} (h : name ∈ lifecycle_tool_names) :
    (name != queryRun.name) = true := by
  simp [lifecycle_tool_names] at h
  rcases h with h | h <;> rw [h] <;> decide

/-- Both lifecycle tools use the same settled owner result on both methods,
regardless of MCP's writer and delivery inputs. -/
theorem ready_mcp_preserves_lifecycle (context : BackendContext) (input : InvokeRequest)
    (delegation : EndpointGrant) (receipt : C201ScopeReceipt) (ports : OwnerPorts)
    (writer : DraftC210ExactUtf8Write.Import) (stem : String) (size : ReceivedOwnerReply → Nat)
    (csv : ReceivedOwnerReply → Option String) (trace : String)
    (tool : input.request.name ∈ lifecycle_tool_names) :
    mcp_invoke context input delegation receipt ports writer stem size csv trace =
      iwe_invoke context input delegation receipt ports trace := by
  unfold mcp_invoke mcpMethod iwe_invoke iweMethod
  split <;> simp_all [lifecycle_is_not_query tool]

/-- Under the shared readiness admission, the IWE method (and therefore MCP
for both lifecycle tools) uses the existing EP32 lifecycle owner call. -/
theorem ready_iwe_preserves_lifecycle (context : BackendContext) (input : InvokeRequest)
    (delegation : EndpointGrant) (receipt : C201ScopeReceipt) (ports : OwnerPorts) (trace : String)
    (receipt_admitted : (receipt.ready && receipt.scope == context.access.binding.scope &&
      receipt.project == context.access.binding.receipt) = true)
    (tool : input.request.name ∈ lifecycle_tool_names) :
    iwe_invoke context input delegation receipt ports trace =
      delivered (invoke_lifecycle_owner context input delegation ports.lifecycle trace) := by
  change delivered (if receipt.ready && receipt.scope == context.access.binding.scope &&
      receipt.project == context.access.binding.receipt then invoke context input delegation ports trace
    else .failed (.internal_error .route_unavailable trace)) = _
  simp only [receipt_admitted, if_true, invoke]
  by_cases query : input.request.name == queryRun.name
  · have contrad := lifecycle_is_not_query tool
    simp_all
  · simp [query]
