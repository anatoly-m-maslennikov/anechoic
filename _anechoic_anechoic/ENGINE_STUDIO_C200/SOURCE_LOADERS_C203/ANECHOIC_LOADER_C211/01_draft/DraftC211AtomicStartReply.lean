import DraftC211AtomicStagePlan
import LoaderStartOwnerDraft

namespace Anechoic.AnechoicLoad.AtomicReview

open FormalSpec
open Anechoic.Foreground
open Anechoic.LocalDatabase (CommitReceipt)
open Anechoic.Programmatic.SourceLoaderWire

def wireCommit (commit : CommitReceipt) : WireCommit :=
  ⟨commit.connection.connection_id, commit.transaction_id, commit.commit_id⟩

private def stageResult (settled : AtomicLoadReceipt) : AtomicStageResult :=
  let batch := settled.batch
  ⟨⟨batch.scope, batch.watcher, batch.generation, batch.previousGeneration, "foreground",
      batch.coveredPaths, batch.observedEffects, none, batch.coveredSince, batch.coveredThrough⟩,
    ⟨settled.issue_paths⟩, wireCommit settled.commit, ⟨settled.model, settled.artifact⟩⟩

private def databaseCode : Anechoic.LocalDatabase.Fault → String
  | .server_unavailable => "server_unavailable"
  | .database_missing _ => "database_missing"
  | .database_already_exists _ => "database_already_exists"
  | .create_failed _ => "create_failed"
  | .create_cleanup_failed _ => "create_cleanup_failed"
  | .create_outcome_unknown _ => "create_outcome_unknown"
  | .open_failed _ => "open_failed"
  | .read_failed _ => "read_failed"
  | .write_connection_busy _ => "write_connection_busy"
  | .transaction_aborted _ | .database (.table_write_failed ..) => "transaction_aborted"
  | .database failure => failure.kind.code

private def wireCode : CallError Failure → String
  | .invalid_input _ => "invalid_input"
  | .internal_error cause _ => match cause with
    | .database fault => databaseCode fault
    | .read_source _ => "read_source"
    | .invalid_capture => "invalid_capture"
    | .wrong_snapshot => "wrong_snapshot"
    | .projection_failed => "projection_failed"
    | .projection_shape _ => "projection_shape"
    | .projection_rule_unavailable _ => "projection_rule_unavailable"
    | .wrong_database_request => "wrong_database_request"
    | .required_request_refused _ => "required_request_refused"
    | .invalid_schema_bundle => "invalid_schema_bundle"

/-- The packaged atomic C211 path supplies no wire warnings or diagnostic trace.
    Carry the primary error, its ordered additional failures, and only the
    already-confirmed effects of EP23. Registration remains owner evidence. -/
def relayAtomicStaging (settled : PipelineReply AtomicLoadReceipt) : AtomicStagingReply :=
  let outcome := match settled.result with
    | .ok receipt => .ok (stageResult receipt)
    | .error errors => .error (.reported (wireCode errors.first) none
        (errors.rest.map fun additional => .reported (wireCode additional) none []))
  ⟨outcome, [], settled.confirmed_effects.map wireCommit⟩

end Anechoic.AnechoicLoad.AtomicReview
