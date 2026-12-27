import ReadyC206Component
import ReadyC210Component
import ReadyC206Entry
import ReadyC207Entry
import ServiceRoutingChecks

namespace Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.ReadyDeliveryJointChecks

open FormalSpec DraftSplitDelivery

-- The private writer has matching caller/provider declarations and neither
-- C207 nor IWE selects a delivery mode or holds this write edge.
#guard (ReadyC206Entry.checkQueryDeliveryOwnership ReadyC207Entry.c207QueryDeliveryClaim
  ReadyC210Component.c210QueryDeliveryClaim).isOk
example : ReadyC210Component.c206ExactUtf8WriteImport = DraftC210ExactUtf8Write.Import := rfl
#guard ReadyC206Component.draftInvokeMethodEntries == [.mcpInvoke, .iweInvoke] &&
  requiredNames == [atom_lifecycle_create_update_atom.name, atom_lifecycle_change_atom_status.name, queryRun.name]

-- The C207 call targets EP32 and binds the MCP method's request/reply types,
-- not the legacy Active EP32 aggregate reply type.
example : ReadyC207Entry.Contract.mcp_call_tool.calls =
    [{ target := ⟨"C206", ReadyC206Entry.endpoint_identity.name⟩,
       request := ReadyC206Entry.Contract.invoke_tool.input.parameters, reply := Response }] := rfl

private def mcpContext : McpContext := ⟨"/a", "session-a"⟩
private def target : McpBackendTarget := ⟨⟨some "/a", "instance-a"⟩, some "https://browser.test"⟩
private def request (cell : String) : McpRequest :=
  ⟨mcpContext, ReleaseQuery.admittedQuery.name, .object [("sql", .text
    s!"SELECT letter FROM (VALUES (1, '{cell}'), (2, 'tail')) AS t(seq, letter) ORDER BY seq"),
    ("result_format", .text "json_matrix")]⟩
private def ctx (caller : Component) : BackendContext :=
  ⟨servingProject, publicAccess caller "invoke_tool", { toolRegistry caller with tools := publicTools }⟩
private def grant : EndpointGrant := ⟨sharedProject.scope, .component .apiBackend, .workbench, queryRun.name⟩
private def readiness : C201ScopeReceipt := ⟨sharedProject.scope, sharedProject.receipt, true⟩
private def basis : WorkbenchRunBasis := ⟨sharedProject.scope, "exchange-a", "data-1"⟩

private def ports (reply : ReleaseQuery.QueryOutcome) (ownerExchange := "exchange-a") : OwnerPorts :=
  ⟨fun _ => .terminal_unavailable, fun selected =>
    .received ⟨.workbench, queryRun.name, selected.binding.receipt, sharedProject.scope, ownerExchange,
      .ok reply⟩, basis⟩

private def path := ".anechoic_tmp/query_results/ready-check.csv"

-- A C221-shaped matrix supplies both the compact UTF-8 measurement and the
-- full text expected at the C210 boundary. These are pure Spec inputs, not
-- proof of the Python encoder or a claim that any file was written.
private def matrix (cell : String) : Lean.Json :=
  Lean.Json.mkObj [
    ("query_id", .str basis.run),
    ("columns", .arr #[Lean.Json.mkObj [("name", .str "letter"), ("type", .str "VARCHAR"),
      ("has_values", .bool true)]]),
    ("rows", .arr #[.arr #[.str cell], .arr #[.str "tail"]]),
    ("row_count", Lean.toJson (2 : Nat)), ("source_row_count", Lean.toJson (2 : Nat)),
    ("column_count", Lean.toJson (1 : Nat)), ("offset", Lean.toJson (0 : Nat)),
    ("page_size", Lean.toJson (2 : Nat)), ("has_more", .bool false)]

private def writer (csv : String) (exchange := "exchange-a") : ReadyC210Component.c206ExactUtf8WriteImport :=
  ⟨fun write =>
    if write.scope == readiness.scope && write.project == readiness.project &&
        write.relativePath == path && write.content == csv then
      some ⟨write.scope, write.project, exchange, write.relativePath⟩
    else none⟩

private def throughMcp (req : McpRequest) (reply : ReleaseQuery.QueryOutcome) (bytes : Nat)
    (csv : String) (write : ReadyC210Component.c206ExactUtf8WriteImport) (replyContext := mcpContext)
    (replyExchange := "exchange-a") (ownerExchange := "exchange-a") : Response :=
  ReadyC207Entry.mcp_call_tool target req "exchange-a" "trace" fun input =>
    .received ⟨replyContext, replyExchange,
      ReadyC206Entry.mcp_invoke (ctx .mcp) input grant readiness (ports reply ownerExchange)
        write "ready-check" (fun _ => bytes) (fun _ => some csv) "trace"⟩

private def unchanged (expected : ReleaseQuery.QueryOutcome) (response : Response) : Bool :=
  match response with
  | .unchangedOwnerReply reply => reply.exchangeId == expected.exchange &&
      reprStr reply.reply == reprStr expected.reply.val
  | _ => false

private def unknown (response : Response) : Bool :=
  match response with
  | .backendFailure (.internal_error (.outcome_unknown "exchange-a") "trace") => true
  | _ => false

private def successfulQuerySatisfies (wantedBytes : Nat)
    (check : McpRequest → ReleaseQuery.QueryOutcome → Nat → String → Bool) : Bool :=
  let rec toValue : Nat → Lean.Json → Value
    | 0, _ => .nullValue
    | depth + 1, .obj fields => .object (fields.toList.map fun (key, value) => (key, toValue depth value))
    | depth + 1, .arr items => .array (items.toList.map (toValue depth))
    | _, .str text => .text text
    | _, .bool value => .boolean value
    | _, .num number => match (Lean.Json.num number).getInt? with
      | .ok value => .integer value
      | .error _ => .number (Lean.Json.num number).compress
    | _, .null => .nullValue
  let padding := wantedBytes - (matrix "λ").compress.utf8ByteSize
  let cell := "λ" ++ String.ofList (List.replicate padding 'x')
  let req := request cell
  let payload := matrix cell
  let bytes := payload.compress.utf8ByteSize
  let reply := Reply.succeeded (toValue 8 payload)
  if valid : acceptsReply ReleaseQuery.admittedQuery reply then
    bytes == wantedBytes && bytes > payload.compress.length &&
      acceptsRequest ReleaseQuery.admittedQuery req.arguments &&
      check req ⟨sharedProject.scope, basis.run, ⟨reply, valid⟩⟩ bytes s!"\"letter\"\r\n\"{cell}\"\r\n\"tail\"\r\n"
  else false

#guard successfulQuerySatisfies inlineBoundary fun req reply bytes csv =>
  match throughMcp req reply bytes csv (writer csv) with
  | .resultFile file "csv" => file == path
  | _ => false
#guard successfulQuerySatisfies inlineBoundary fun req reply bytes csv =>
  [writer csv "foreign-write", ⟨fun _ => none⟩].all fun write =>
    match throughMcp req reply bytes csv write with
    | .deliveryFailure => true
    | _ => false
#guard successfulQuerySatisfies (inlineBoundary - 1) fun req reply bytes csv =>
  unchanged reply (throughMcp req reply bytes csv ⟨fun _ => none⟩)
-- Exercise the private IWE method with an admitted Backend context. This must
-- not qualify the Console as a caller on the unchanged EP32 public ingress.
#guard successfulQuerySatisfies inlineBoundary fun req reply _ _ =>
  let input := to_backend_invocation target req "exchange-a"
  unchanged reply (ReadyC206Entry.iwe_invoke (ctx .mcp) input grant readiness (ports reply) "trace")
#guard successfulQuerySatisfies inlineBoundary fun req reply _ _ =>
  let input := to_backend_invocation target req "exchange-a"
  match ReadyC206Entry.iwe_invoke (ctx .iweConsole) input grant readiness (ports reply) "trace" with
  | .backendFailure (.internal_error .route_unavailable "trace") => true
  | _ => false
#guard successfulQuerySatisfies inlineBoundary fun req reply bytes csv =>
  [throughMcp req reply bytes csv (writer csv) { mcpContext with session_id := "foreign-session" },
   throughMcp req reply bytes csv (writer csv) mcpContext "foreign-relay",
   throughMcp req reply bytes csv (writer csv) mcpContext "exchange-a" "foreign-owner"].all unknown

end Anechoic.Programmatic.Endpoint.Stage1.ReleaseCandidate.ReadyDeliveryJointChecks
