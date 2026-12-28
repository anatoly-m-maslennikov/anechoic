import ForegroundTransactions

namespace Anechoic.AnechoicLoad.AtomicReview

open Lean LocalDatabase Foreground
open Anechoic.Programmatic (RuntimeScope)

/-- Fixed by the admitted foreground call, not recovered from its result. -/
structure StartupBinding where
  startupId : String
  scope : RuntimeScope
  database : DatabasePath
  databaseId : String
  storageId : String
  serverInstance : String

def StartupBinding.matches (binding : StartupBinding) (database : ProjectDatabase) : Bool :=
  binding.scope == database.scope &&
    database.writer.matches binding.database binding.serverInstance &&
    [binding.startupId, binding.databaseId, binding.storageId].all (fun value => !value.trimAscii.isEmpty)

private def StartupBinding.markerFields (binding : StartupBinding) : List Json :=
  [binding.startupId, binding.scope.project, binding.scope.runtime, binding.scope.instanceId,
    binding.databaseId, binding.storageId, binding.serverInstance].map toJson

/-- Compose the admitted C217 result query once, with parameters in SQL order.
    Update and report the exact attempt or fail the transaction. -/
def guardedFinish (marker : StartupBinding) (attempt generation model artifact : String)
    (result : SqlStatement) : SqlStatement :=
  ⟨"WITH observed AS MATERIALIZED (" ++ result.sql ++ "), coverage AS (" ++
    "SELECT CASE WHEN count(*) = 1 AND coalesce(bool_and(attempt = ? AND generation = ? AND " ++
    "model = ? AND artifact = ? AND coverage_ok IS TRUE), false) " ++
    "THEN true ELSE error('Expected one exact covered foreground result') END AS exact FROM observed" ++
    "), completed AS (UPDATE anechoic_loader.stg_ops_load_attempts SET status = 'done', generation = ?, " ++
    "generation_no = (SELECT number FROM temp.main.c211_attempt_generation), retained = true, " ++
    "startup_id = ?, project_id = ?, runtime_id = ?, instance_id = ?, database_id = ?, storage_id = ?, " ++
    "server_instance = ?, model_sha256 = ?, artifact_sha256 = ?, stage_transaction_id = attempt_id || '/stage' " ++
    "FROM coverage WHERE exact AND attempt_id = ? AND status = 'started' " ++
    "RETURNING attempt_id AS attempt, generation, model_sha256 AS model, artifact_sha256 AS artifact) " ++
    "SELECT first(attempt) AS attempt, first(generation) AS generation, first(model) AS model, " ++
    "first(artifact) AS artifact, CASE WHEN count(*) = 1 THEN true " ++
    "ELSE error('Expected one foreground completion') END AS coverage_ok FROM completed;",
    result.parameters ++ [attempt, generation, model, artifact, generation].map toJson ++
      marker.markerFields ++ [model, artifact, attempt].map toJson⟩

end Anechoic.AnechoicLoad.AtomicReview
