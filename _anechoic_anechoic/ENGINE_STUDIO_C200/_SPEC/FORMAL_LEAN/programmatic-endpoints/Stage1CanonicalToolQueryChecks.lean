import Stage1CanonicalToolFixtures

namespace Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool

open Fixtures

private def input : ReleaseQuery.QueryRequest := ⟨scope, "ex", ⟨args, by decide⟩⟩
private def binding : QueryReadBinding := ⟨scope, "credential", ⟨"project-db", "storage"⟩⟩
private def admission (operation : DatabaseOperation) (id : String) : DatabaseAdmission :=
  let a : AccessScope := ⟨scope.project, scope.runtime, scope.instanceId, .workbench, "database", "query_run"⟩
  let call : DatabaseCall := ⟨id, binding.database, ⟨a, .dbAdapter, operation.access⟩, operation⟩
  let (adapter, server) := dbRoutes operation
  ⟨call, scope, .workbench, .component .dbAdapter,
    ⟨scope, .component .workbench, .dbAdapter, adapter.name⟩,
    ⟨scope, .component .dbAdapter, .dbServer, server.name⟩,
    ⟨⟨a, .dbAdapter, operation.access, .ro⟩, binding.database, [], []⟩, none⟩
private def native : NativeRead :=
  let opened := admission (.openConnection .ro) "open"
  ⟨binding.credentialRef, opened,
    ⟨opened.call, ⟨"conn", binding.database, scope.project, scope.runtime, scope.instanceId, .workbench, .ro⟩⟩,
    admission (.query "conn" ⟨"SELECT 1", "no-params"⟩) input.exchange⟩

#guard matchesQueryRead input binding native
#guard !matchesQueryRead input { binding with database := ⟨"foreign-db", "other"⟩ } native
#guard !matchesQueryRead input binding { native with credentialRef := "foreign" }
#guard !matchesQueryRead input binding { native with opening := { native.opening with
  connection := { native.opening.connection with instanceId := "foreign" } } }
#guard !matchesQueryRead input binding { native with
  sqlAdmission := admission (.query "conn" ⟨"SELECT 2", "no-params"⟩) input.exchange }
#guard !matchesQueryRead input binding { native with
  sqlAdmission := admission (.transaction "conn" "commit" [⟨"SELECT 1", "no-params"⟩]) input.exchange }

private def text : String := String.ofList (List.replicate 4352 'a')
private def matrix : Value := .object [
  ("query_id", .text "result"), ("columns", .array [.object [
    ("name", .text "s"), ("type", .text "unknown"), ("has_values", .boolean true)]]),
  ("row_count", .integer 1), ("source_row_count", .integer 1), ("column_count", .integer 1),
  ("offset", .integer 0), ("page_size", .integer 1), ("has_more", .boolean false),
  ("rows", .array [.array [.text text]])]

private def inlineThroughOwners (observedExchange : String) : Bool :=
  if valid : acceptsReply ReleaseQuery.admittedQuery (.succeeded matrix) then
    let outcome : ReleaseQuery.QueryOutcome := ⟨scope, input.exchange, ⟨.succeeded matrix, valid⟩⟩
    let owner := solveQueryOwner binding native (fun call => some ⟨call, .queried, outcome⟩) "t" input
    let ports : OwnerPorts := ⟨fun _ => .not_dispatched,
      fun _ => .received ⟨.workbench, queryRun.name, project.receipt, scope, observedExchange, owner⟩⟩
    let mcpCtx : McpContext := ⟨"/a", "session"⟩
    let mcpRequest : McpRequest := ⟨mcpCtx, queryRun.name, args⟩
    let sent := callTool ⟨target, none⟩ mcpRequest "ex" "t" (fun invoked =>
      .received ⟨mcpCtx, "ex", invoke bound invoked grant ports "t"⟩)
    match sent with
    | .terminal reply => reprStr reply.reply.payload == reprStr (some matrix) && text.utf8ByteSize > 4096
    | .failed (.internal_error (.outcome_unknown "ex") "t") => observedExchange != "ex"
    | _ => false
  else false

#guard inlineThroughOwners "ex"
#guard inlineThroughOwners "wrong"
#guard match solveQueryOwner binding native (fun _ => none) "t" input with
  | .error (.internal_error (.outcome_unknown "ex") "t") => true
  | _ => false

end Anechoic.Programmatic.Endpoint.Stage1.CanonicalTool
