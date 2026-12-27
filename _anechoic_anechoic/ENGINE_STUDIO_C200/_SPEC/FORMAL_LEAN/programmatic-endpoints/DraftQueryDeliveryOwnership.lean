import project.anechoic_structure

/-! Shared Draft review contract for the query-result delivery job. This
models declarations, not a new endpoint, grant, or runtime dispatch. -/
namespace Anechoic.Programmatic.Endpoint.DraftQueryDeliveryOwnership

inductive Job where
  | selectQueryResultDelivery
  deriving DecidableEq

inductive CallerMethod where
  | c207CallTool
  | c206McpInvoke
  | c206IweInvoke
  deriving DecidableEq

inductive WriterMethod where
  | c210ExactUtf8Write
  deriving DecidableEq

structure Edge where
  job : Job
  caller : CallerMethod
  writer : WriterMethod
  deriving DecidableEq

abbrev queryResultDelivery : Job := .selectQueryResultDelivery
abbrev exactWriteEdge : Edge := ⟨queryResultDelivery, .c206McpInvoke, .c210ExactUtf8Write⟩

structure Claim (_owner : Component) where
  selects : List Job
  uses : List Edge
  supplies : List Edge

/-- Check the claims from all three Draft carriers together. The same edge
must be declared at its caller and provider; neither is inferred from prose. -/
def check (relay : Claim .mcp) (backend : Claim .apiBackend) (writer : Claim .fileAdapter) :
    Except String Unit :=
  if queryResultDelivery ∈ relay.selects ∧ queryResultDelivery ∈ backend.selects then
    .error "C207 and C206 both claim query-result delivery selection"
  else if relay.selects ≠ [] ∨ backend.selects ≠ [queryResultDelivery] ∨ writer.selects ≠ [] then
    .error "C206 must be the sole query-result delivery selector"
  else if backend.uses ≠ [exactWriteEdge] ∨ writer.supplies ≠ [exactWriteEdge] then
    .error "C206 MCP and C210 must both declare the private exact-write edge"
  else if relay.uses ≠ [] ∨ relay.supplies ≠ [] ∨ backend.supplies ≠ [] ∨ writer.uses ≠ [] then
    .error "Unexpected query-result delivery edge"
  else .ok ()

end Anechoic.Programmatic.Endpoint.DraftQueryDeliveryOwnership
