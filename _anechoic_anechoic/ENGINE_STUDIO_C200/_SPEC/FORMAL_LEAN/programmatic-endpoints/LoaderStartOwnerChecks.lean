import c211_start_loaders

open Anechoic.Programmatic Anechoic.Programmatic.SourceLoaderWire

private def project : ProjectBinding :=
  ⟨⟨"project", "runtime", "instance"⟩, "/project/.anechoic", "manifest", ⟨"/project/atoms.duckdb"⟩,
    "storage", "server", "watcher", ["/project/.anechoic"], none⟩
private def projection : ProjectionIdentity := ⟨"model", "artifact"⟩
private def expected : StartExpectation := ⟨project, "initial", "g1", projection⟩
private def request : StartRequest := ⟨project.anechoic_folder, expected⟩

private def stageReply : AtomicStagingReply :=
  let start : WireCommit := ⟨"writer", "initial/start", "start"⟩
  let stage : WireCommit := ⟨"writer", "initial/stage", "stage"⟩
  let batch : AtomicForegroundBatch :=
    ⟨project.scope, project.watcher_id, "g1", none, "foreground", project.coverage, [], none, none, none⟩
  ⟨.ok ⟨batch, ⟨[]⟩, stage, projection⟩, [], [start, stage]⟩

#eval show IO Unit from do
  let events ← IO.mkRef ([] : List String)
  let ports : StartOwnerPorts Unit := ⟨
    fun _ => do events.modify (· ++ ["register"]); return .ok (),
    fun _ => do events.modify (· ++ ["inventory"]); return some project.coverage,
    fun _ _ _ => do events.modify (· ++ ["stage"]); return some stageReply⟩
  let .ok result ← start_loaders request project projection ports
    | throw (IO.userError "Expected a confirmed start")
  unless result.registration == some ⟨project, expected.attempt_id⟩ &&
      result.staging.confirmed_effects == stageReply.confirmed_effects &&
      (← events.get) == ["register", "inventory", "stage"] do
    throw (IO.userError "Start did not retain the exact registration and ordered effects")
  let .ok refused ← start_loaders request project projection { ports with inventory := fun _ => pure none }
    | throw (IO.userError "Expected an explicit source-read failure")
  let .error (.reported "read_source" none []) := refused.staging.outcome
    | throw (IO.userError "Expected source-read failure before stage dispatch")
  unless refused.registration == result.registration && refused.staging.confirmed_effects.isEmpty &&
      (← events.get) == ["register", "inventory", "stage", "register"] do
    throw (IO.userError "Source-read failure changed registration or dispatched staging")
