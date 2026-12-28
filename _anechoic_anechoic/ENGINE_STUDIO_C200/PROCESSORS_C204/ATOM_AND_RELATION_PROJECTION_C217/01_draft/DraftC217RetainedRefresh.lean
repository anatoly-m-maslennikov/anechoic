import FormalActivationInputs
import ProjectionMaintenanceSql

namespace Anechoic.Model.Stage1RetainedRefresh

open Lean (Json)
open Anechoic.LocalDatabase
open Anechoic.Programmatic (RuntimeScope)
open ProjectionMaintenanceSql (requireExactOutcomeCoverage)

/-- The exact foreground inputs and verified effective basis for one refresh.
    This is not a new Loader attempt or a request to capture files. -/
structure Selection where
  scope : RuntimeScope
  attempt : String
  generation : String
  startup : String
  database : String
  storage : String
  server : String
  canonicalModel : String
  canonicalArtifact : String
  effectiveModel : String
  deriving DecidableEq

/-- Pin the existing retained snapshot in the publication transaction. Guard
    the current effective Model and complete resolved Template rows even if
    the projected layout is unchanged. `templateRows` is the exact ordered
    native JSON snapshot already checked against the paired effective package. -/
def pinRetainedGeneration (selection : Selection) (templateRows : String) : SqlStatement :=
  ⟨"CREATE TEMP TABLE c217_refresh_generation AS " ++
    "SELECT CASE WHEN count(*)=1 AND EXISTS (SELECT 1 FROM canon.mrt_model " ++
    "HAVING count(*)=1 AND min(basis)=? AND min(sha256(model::VARCHAR))=min(basis)) " ++
    "AND EXISTS (SELECT 1 FROM canon.mrt_resolved_templates t " ++
    "HAVING count(*)>0 AND count(*)=count(*) FILTER (WHERE basis=?) " ++
    "AND to_json(list(to_json(t) ORDER BY to_json(t)::VARCHAR))::VARCHAR=?::VARCHAR) AND ?<>? " ++
    "AND NOT EXISTS (SELECT 1 FROM anechoic_loader.stg_ops_load_attempts WHERE status='started') " ++
    "THEN min(generation_no) ELSE error('C217 startup reprojection basis does not match') END AS number " ++
    "FROM anechoic_loader.stg_ops_load_attempts WHERE status='done' AND retained " ++
    "AND attempt_id=? AND generation=? AND startup_id=? AND project_id=? AND runtime_id=? AND instance_id=? " ++
    "AND database_id=? AND storage_id=? AND server_instance=? AND model_sha256=? AND artifact_sha256=? " ++
    "AND stage_transaction_id=? AND generation_no>0 AND generation_no=(SELECT max(generation_no) " ++
    "FROM anechoic_loader.stg_ops_load_attempts WHERE status='done');",
    [selection.effectiveModel, selection.effectiveModel, templateRows, selection.effectiveModel,
      selection.canonicalModel, selection.attempt, selection.generation, selection.startup, selection.scope.project,
      selection.scope.runtime, selection.scope.instanceId, selection.database, selection.storage, selection.server,
      selection.canonicalModel, selection.canonicalArtifact, selection.attempt ++ "/stage"].map Json.str⟩

/-- Full live roster in the selected half-open validity interval, not the
    ordinary per-generation delta. Read only the already staged input. -/
def retainedCarriers : SqlStatement :=
  ⟨"SELECT s.filepath AS path,s.filename,s.header,s.content FROM anechoic_loader.stg_atoms s " ++
    "JOIN temp.main.c217_refresh_generation g ON s.valid_from<=g.number " ++
    "AND (s.valid_until IS NULL OR s.valid_until>g.number)", []⟩

def requireFullCoverage (verdicts : SqlStatement) : SqlStatement :=
  requireExactOutcomeCoverage ⟨"SELECT path FROM (" ++ retainedCarriers.sql ++ ") retained", []⟩ verdicts

end Anechoic.Model.Stage1RetainedRefresh
