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

-- SHA-256 of "AN-S-5352@5 EP23 atomic recording fixture model" and the
-- same label ending in "artifact"; these pins name fixtures, not C217 output.
private def basisFor (request : LoadRequest) : CheckedProjectionBasis :=
  ⟨scope, database.writer.database, request.attempt_id, request.batch.generation,
    "5fe20bb597b20ebf07a5b50c15d5c3af57f958eb2f49bd17f83ca3bdfee2553c",
    "843f1f8513c498c6bf1e488d4c05a8ba2e6fea0275e45f85a2c825e71d4c7a5c",
    projection, if request.batch.phase == .foreground then some startup else none⟩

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
  if let some binding := basis.startup then
    let marker := guardedFinish binding basis.attempt basis.generation basis.model basis.artifact basis.writes.result
    unless ((tx.first :: tx.rest)[issued.checkedIndex]?).any (fun stmt =>
        stmt.sql == marker.sql && stmt.parameters == marker.parameters) do
      throw "Startup completion is not bound to this transaction's exact coverage slot"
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

private def runWith (c : Case) (basis : CheckedProjectionBasis)
    (edit : TransactionRequest → String × TransactionObservation → String × TransactionObservation) :
    PipelineReply AtomicLoadReceipt :=
  let issued := ports c basis
  _root_.load_anechoic database ⟨watcher, none⟩
    { issued with observe := fun tx => edit tx (issued.observe tx) } basis "fixture" c.request

-- Unknown settlement never becomes foreground success or a confirmed failure
-- marker. A matched commit with missing coverage is still a confirmed effect,
-- but must not create a successful receipt.
#guard selected.head?.any fun c =>
  let basis := basisFor c.request
  let start := [c.request.attempt_id ++ "/start"]
  let effects := fun (reply : PipelineReply AtomicLoadReceipt) => reply.confirmed_effects.map (·.transaction_id)
  let foreign := runWith c basis fun _ (_, observed) => ("other-attempt/stage", observed)
  let lost := runWith c basis fun tx _ => (tx.transaction_id, .missing_reply "fixture")
  let noCoverage := runWith c basis fun tx _ => (tx.transaction_id, .committed (receipt tx) [])
  let wrongWriter := runWith c basis fun tx (_, observed) =>
    let changed := { receipt tx with connection := { tx.connection with connection_id := "other-writer" } }
    (tx.transaction_id, match observed with
      | .committed _ rows => .committed changed rows
      | _ => observed)
  [foreign, lost, wrongWriter].all (fun reply => reply.is_unknown && !reply.result.isOk && effects reply == start) &&
    !noCoverage.result.isOk && !noCoverage.is_unknown &&
    effects noCoverage == start ++ [c.request.attempt_id ++ "/stage"]

#guard selected.head?.any fun c =>
  let basis := basisFor c.request
  let edits : List CheckedProjectionBasis :=
    [{ basis with database := ⟨"/foreign/project.duckdb"⟩ }, { basis with generation := "stale" },
     { basis with attempt := "other" }, { basis with startup := none },
     { basis with startup := basis.startup.map (fun input => { input with serverInstance := "foreign" }) }]
  edits.all fun rejected =>
    let reply := runWith c rejected fun _ value => value
    !reply.result.isOk && reply.confirmed_effects.isEmpty

private def render : Except String Json := do
  let items ← selected.mapM atomicCase
  let some source := activeCarrierFor endpoint_identity.owner endpoint_identity.name
    | throw "Missing emitted Active EP23 authority"
  unless source.atom_id == "AN-S-5352" && source.revision == "5" do
    throw "Expected emitted Active AN-S-5352@5"
  let authority := Json.mkObj [("component", .str "C211"), ("endpoint", .str endpoint_identity.name),
    ("endpoint_id", .str endpoint_id), ("path", .str source.path), ("atom_id", .str source.atom_id),
    ("revision", .str source.revision), ("sha256", .str source.sha256)]
  let some initial := selected.head? | throw "Missing initial atomic fixture"
  let basis := basisFor initial.request
  return Json.mkObj [("schema", .str "c211-atomic-load-cases/v1"), ("authority", authority),
    ("model", .str basis.model), ("artifact", .str basis.artifact),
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
