import DraftC201DatabaseStartupEvidence
import LocalDatabase

namespace Anechoic.Programmatic.DatabaseStartupReview

open Lean LocalDatabase

private def markerColumns : List String :=
  ["startup_id", "project_id", "runtime_id", "instance_id", "database_id", "storage_id",
    "server_instance", "model_sha256", "artifact_sha256", "stage_transaction_id"]

private def readColumns : List String := ["status", "attempt_id", "generation"] ++ markerColumns

def markerRead (database : DatabasePath) (reader : Connection .ro)
    (expected : ForegroundSelection) : Except String ReadRequest :=
  if reader.matches database expected.scope.server then
    .ok ⟨reader, ⟨"SELECT " ++ String.intercalate ", " readColumns ++
      " FROM anechoic_loader.stg_ops_load_attempts WHERE attempt_id = ?", [.str expected.attempt]⟩⟩
  else .error "Startup read does not match the selected Project database and server"

/-- An ordinary attempt row cannot supply startup evidence. A claimed marker
    must fit the complete shape; the caller then compares the decoded fields
    to its independent selection, not to another value from the same result. -/
def decodeMarker (issuedAttempt : String) (result : QueryRows) : Except String (Option ObservedForeground) :=
  if result.columns.map (·.name) != readColumns then .error "Unexpected startup result columns"
  else match result.rows with
    | [] => .ok none
    | [[.str "done", .str attempt, .str generation, .str startup,
        .str project, .str runtime, .str instanceId, .str database, .str storage, .str server,
        .str model, .str artifact, .str transaction]] =>
      .ok (some ⟨⟨⟨project, runtime, instanceId, database, storage, server⟩,
        startup, attempt, generation, model, artifact⟩, transaction⟩)
    | [.str status :: .str attempt :: generation :: fields] =>
      if attempt == issuedAttempt && fields == List.replicate markerColumns.length .null &&
          (match status, generation with
          | "started", .null | "failed", .null | "done", .str _ => true
          | _, _ => false) then .ok none
      else .error "Incomplete startup marker"
    | _ => .error "Expected at most one load attempt row"

end Anechoic.Programmatic.DatabaseStartupReview
