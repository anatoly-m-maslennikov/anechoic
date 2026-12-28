import C211LoadCaseFixtures
import C211LoadCaseJson

/-! Legacy C211 staging-only regression vectors; not the Active atomic EP23 entry. -/
namespace C211LoadCases

open Lean Anechoic.AnechoicLoad Anechoic.Foreground Anechoic.LocalDatabase
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

open C211LoadCaseFixtures C211LoadCaseJson

private def stageJson (c : Case) : Json :=
  let tx := stage_transaction database.writer c.request c.capture.changes
  Json.mkObj [("transaction_id", .str tx.transaction_id),
    ("statements", toJson ((tx.first :: tx.rest).map statementJson))]
private def captureResult (c : Case) : String :=
  let ports : LoadPorts :=
    { capture := (fun _ => .ok c.capture),
      commit := (fun _ => { result := .error ⟨.invalid_input "unused", []⟩ }) }
  match (capture_carriers ports c.request "fixture-trace").result with
  | .ok _ => "ok"
  | .error errors => match errors.first with
    | .internal_error .invalid_capture _ => "invalid_capture"
    | _ => "other_error"
private def jsonCase (c : Case) (modelAccepts : Option Bool := none) : Json := Json.mkObj <| [
  ("name", .str c.name), ("request", requestJson c.request), ("capture", captureJson c.capture),
  ("start", statementJson (StageSql.start_attempt c.request.attempt_id)),
  ("fail", statementJson (StageSql.fail_attempt c.request.attempt_id)),
  ("expected", Json.mkObj [("admitted", toJson (admits_load database watcher c.request)),
    ("capture", .str (captureResult c))])] ++
  (if c.stage then [("stage", stageJson c)] else []) ++
  (modelAccepts.toList.map fun accepts => ("c213_model_accepts", toJson accepts))

private def document : Json := Json.mkObj [
  ("schema", .str "c211-load-cases/v1"),
  ("database", Json.mkObj [("scope", scopeJson database.scope),
    ("writer", Json.mkObj [("path", .str database.writer.database.path),
      ("server_instance", .str database.writer.server_instance),
      ("connection_id", .str database.writer.connection_id)])]),
  ("watcher", Json.mkObj [("scope", scopeJson watcher.scope), ("id", .str watcher.id),
    ("anechoic_roots", toJson (watcher.roots .anechoic)),
    ("implementation_roots", toJson (watcher.roots .implementation))]),
  ("cases", toJson (cases.map (fun c => jsonCase c) ++
    modelCases.map (fun (c, accepts) => jsonCase c (some accepts))))]

#guard cases.length == 25 && (cases.map (·.name)).eraseDups.length == cases.length &&
  (cases.filter (·.stage)).length == 4 &&
  cases.all (fun c => !c.stage || (admits_load database watcher c.request && captureResult c == "ok")) &&
  cases.any (fun c => c.name == "capture_reordered" && captureResult c == "invalid_capture") &&
  cases.any (fun c => c.name == "parsed_model_agnostic" && captureResult c == "ok") &&
  cases.any (fun c => c.name == "malformed_empty_code" && captureResult c == "invalid_capture")

#guard modelCases.map Prod.snd == [true, false, false] &&
  modelCases.all (fun (c, _) => admits_load database watcher c.request && captureResult c == "ok" && c.stage)

end C211LoadCases

open C211LoadCases

def main (args : List String) : IO Unit := do
  let [path] := args | throw (IO.userError "expected exactly one output path")
  if path.isEmpty then throw (IO.userError "output path must not be empty")
  IO.FS.writeFile path (document.compress ++ "\n")
