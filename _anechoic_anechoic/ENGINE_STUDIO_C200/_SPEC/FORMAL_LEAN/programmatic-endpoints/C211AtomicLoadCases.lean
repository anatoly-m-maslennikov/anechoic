import c211_load
import C211LoadCaseFixtures
import C211LoadCaseJson

/-! Three EP23 vectors using the emitted Active Solution and recording fixtures.
    These fixtures do not read files, execute SQL, or call the C217 or native ports. -/
namespace C211AtomicLoadCases

open Lean Anechoic.AnechoicLoad Anechoic.AnechoicLoad.AtomicReview
open Anechoic.Foreground Anechoic.LocalDatabase Anechoic.Programmatic.Endpoint
open C211LoadCaseFixtures C211LoadCaseJson

private def projection : ProjectionStatements :=
  ⟨[⟨"SELECT 'checked projection fixture'", []⟩], ⟨"SELECT 'checked coverage fixture'", []⟩⟩

private def startup : StartupBinding :=
  ⟨"startup", scope, database.writer.database, "fixture", "fixture-store", database.writer.server_instance⟩

private def basisFor (request : LoadRequest) : CheckedProjectionBasis :=
  ⟨scope, database.writer.database, request.attempt_id, request.batch.generation,
    "model", "artifact", projection, if request.batch.phase == .foreground then some startup else none⟩

private def coverageIndex (tx : TransactionRequest) (foreground : Bool) : Nat :=
  (tx.first :: tx.rest).length - (if foreground then 2 else 3)

private def receipt (tx : TransactionRequest) : CommitReceipt :=
  ⟨tx.connection, tx.transaction_id, "commit:" ++ tx.transaction_id⟩

private def ports (c : Case) (basis : CheckedProjectionBasis) : AtomicLoadPorts :=
  let attempt := c.request.attempt_id
  let start := StageSql.start_attempt attempt
  let fail := StageSql.fail_attempt attempt
  let columns := ["attempt", "generation", "model", "artifact", "coverage_ok"]
  let rows : QueryRows := ⟨columns.map (fun name => ⟨name, "fixture"⟩),
    [[toJson attempt, toJson basis.generation, toJson basis.model, toJson basis.artifact, toJson true]]⟩
  let stages := [(attempt ++ "/start", start), (attempt ++ "/failed", fail)]
  ⟨⟨fun _ => .ok c.capture, fun tx =>
    if tx.connection == database.writer && tx.rest.isEmpty &&
        stages.any (fun (id, stmt) => tx.transaction_id == id &&
          tx.first.sql == stmt.sql && tx.first.parameters == stmt.parameters) then
      ⟨.done, .ok (receipt tx), []⟩
    else ⟨.done, .error ⟨.invalid_input "unexpected marker transaction", []⟩, []⟩⟩,
   fun tx => (attempt ++ "/stage", .committed (receipt tx)
     ((List.range (tx.rest.length + 1)).map (fun i =>
       if i == coverageIndex tx basis.startup.isSome then some rows else none)))⟩

private def stageOutcome (c : Case) (basis : CheckedProjectionBasis) (result : AtomicLoadReceipt) : Except String Json := do
  let issued ← issueCapture database c.request c.capture.changes basis
  let tx := issued.transaction
  let issues := if c.name == "incremental_move_malformed" then ["atoms/b"] else []
  unless c.stage && result.scope == scope && result.attempt == c.request.attempt_id &&
      result.generation == basis.generation && result.model == basis.model && result.artifact == basis.artifact &&
      result.commit.matches tx && result.issue_paths == issues && issued.checkedIndex == coverageIndex tx basis.startup.isSome do
    throw s!"Unexpected atomic receipt or coverage slot for {c.name}"
  return Json.mkObj [("status", .str "ok"), ("issues", toJson result.issue_paths),
    ("transaction_id", .str tx.transaction_id), ("coverage_index", toJson issued.checkedIndex),
    ("statements", toJson ((tx.first :: tx.rest).map statementJson))]

private def atomicCase (c : Case) : Except String Json := do
  let request := c.request
  let basis := basisFor request
  let reply := _root_.load_anechoic database ⟨watcher, none⟩ (ports c basis) basis "fixture" request
  let effects := reply.confirmed_effects.map (fun tx => [tx.transaction_id, tx.commit_id])
  let suffix := if c.stage then "/stage" else "/failed"
  let expected := [request.attempt_id ++ "/start", request.attempt_id ++ suffix]
  unless effects == expected.map (fun tx => [tx, "commit:" ++ tx]) &&
      reply.confirmed_effects.all (·.connection == database.writer) && reply.warnings.isEmpty do
    throw s!"Unexpected confirmed effects for {c.name}"
  let outcome ← match reply.result with
    | .ok result => stageOutcome c basis result
    | .error ⟨.internal_error .invalid_capture _, []⟩ =>
      if !c.stage then pure (Json.mkObj [("status", .str "invalid_capture")])
      else throw s!"Unexpected capture failure for {c.name}"
    | .error _ => throw s!"Unexpected outcome for {c.name}"
  return Json.mkObj [("name", .str c.name), ("request", requestJson request), ("capture", captureJson c.capture),
    ("startup_id", toJson (basis.startup.map (·.startupId))),
    ("start", statementJson (StageSql.start_attempt request.attempt_id)),
    ("fail", statementJson (StageSql.fail_attempt request.attempt_id)),
    ("atomic_outcome", outcome), ("effects", toJson effects)]

private def names : List String := ["initial", "incremental_move_malformed", "capture_reordered"]
private def selected : List Case := cases.filter (fun c => names.contains c.name)
#guard selected.map (·.name) == names

private def render : Except String Json := do
  let items ← selected.mapM atomicCase
  let some source := activeCarrierFor endpoint_identity.owner endpoint_identity.name
    | throw "Missing emitted Active EP23 authority"
  unless source.atom_id == "AN-S-5352" && source.revision == "5" do
    throw "Expected emitted Active AN-S-5352@5"
  let authority := Json.mkObj [("component", .str "C211"), ("endpoint", .str endpoint_identity.name),
    ("endpoint_id", .str endpoint_id), ("path", .str source.path), ("atom_id", .str source.atom_id),
    ("revision", .str source.revision), ("sha256", .str source.sha256)]
  return Json.mkObj [("schema", .str "c211-atomic-load-cases/v1"), ("authority", authority),
    ("projection", toJson ((projection.body ++ [projection.result]).map statementJson)),
    ("database_id", .str startup.databaseId), ("storage_id", .str startup.storageId),
    ("server_instance", .str startup.serverInstance), ("cases", toJson items)]

end C211AtomicLoadCases

open C211AtomicLoadCases

def main (args : List String) : IO Unit := do
  let [path] := args | throw (IO.userError "expected exactly one output path")
  if path.isEmpty then throw (IO.userError "output path must not be empty")
  match render with
  | .ok doc => IO.FS.writeFile path (doc.compress ++ "\n")
  | .error diagnostic => throw (IO.userError diagnostic)
