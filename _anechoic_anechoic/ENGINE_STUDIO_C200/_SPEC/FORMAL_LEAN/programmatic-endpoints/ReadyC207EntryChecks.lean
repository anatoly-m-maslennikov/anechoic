open FormalSpec Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic.Endpoint.Stage1 Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate

example : endpoint_identity.key = ⟨.mcp, "mcp_call_tool"⟩ := rfl
example : Contract.mcp_call_tool.input.endpoint = endpoint_identity.name := rfl
example : mcp_call_tool = ReadyC207DeliveryRelay.relay := rfl

def expectedSolutionType := ReadyC207DeliveryRelay.solutionType Contract.mcp_call_tool
run_cmd FormalSpec.check_exact_solution_type ``mcp_call_tool ``expectedSolutionType
run_cmd FormalSpec.check_endpoint_solutions (some [endpoint_identity.name])
