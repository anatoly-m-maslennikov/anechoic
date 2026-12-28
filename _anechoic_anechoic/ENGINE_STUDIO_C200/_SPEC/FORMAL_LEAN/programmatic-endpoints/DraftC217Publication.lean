import DraftC217StageSelection
import AtomProjectionScoped

namespace Anechoic.AtomPublication.SeparateProcess

open FormalSpec Anechoic.Foreground
open Anechoic.Programmatic.Endpoint (AtomProjectionRequest AtomProjectionCommit DataObject atomPublicationCatalog)
open Anechoic.LocalDatabase (Connection CommitReceipt ReadRequest SqlStatement TransactionRequest DatabaseReply)

structure ProjectionCommit where
  private mk ::
  publication : AtomProjectionCommit
  objects : List DataObject
  database_commit : CommitReceipt

structure Ports where
  /-- Decode the single exact query on the supplied C217 RO connection, preserving the
  raw row images. Resolve the installed metadata as on the Active path; SQL is not
  authority for a previous publication receipt. -/
  read_snapshot : ReadRequest → Option (RetainedObservation DraftScoped.Snapshot)
  validation : DraftScoped.Ports StagingCommitEvidence
  commit : TransactionRequest → DatabaseReply CommitReceipt

abbrev access := Anechoic.AtomPublication.access

def contract (binding : Api.IpcBinding) : Api.IpcContract access where
  binding := binding
  call_scope := .project_runtime_instance
  caller := .only [.component "Engine Runtime"]
  input := .call "publish_atoms_and_relations" ProjectionInput
  output := PipelineReply ProjectionCommit
  typed_errors := PipelineReply.typed_errors ProjectionCommit
  side_effects := .from_access (.db .rw)
  schema_effects := access.db.definitions

def solution_type (endpoint : Api.IpcContract access) : Type :=
  ProjectDatabase → Connection .ro → IssuedStagePin → Ports → String → endpoint.input.parameters → endpoint.output

private def commit_projection (database : ProjectDatabase) (ports : Ports) (request : AtomProjectionRequest)
    (plan : String × List SqlStatement) (trace : String) : PipelineReply ProjectionCommit :=
  let transaction_id := request.jobId ++ "/projection"
  match plan with
  | (_, []) => .failure (.internal_error .projection_failed trace)
  | (generation, first :: rest) =>
    (submit_transaction ports.commit database trace transaction_id
      ⟨database.writer, transaction_id, first, rest⟩).and_then fun committed =>
      .ok ⟨⟨request, .atomProjection, generation⟩, atomPublicationCatalog, committed⟩

/-- Bind the accepted receipt to RO data only after both independent admissions.
The only C209 commit produced here is C217's, settled once on its issued writer. -/
def publish (database : ProjectDatabase) (reader : Connection .ro) (pin : IssuedStagePin)
    (ports : Ports) (trace : String) (input : ProjectionInput) : PipelineReply ProjectionCommit := Id.run do
  unless admits_selection database reader pin input do
    return .failure (.invalid_input "Expected the issued C211 staging evidence and matching Project database")
  let some (snapshot, evidence) := select_snapshot database reader pin input ports.read_snapshot
    | return .failure (.internal_error .wrong_snapshot trace)
  let basis : DraftScoped.Basis StagingCommitEvidence := ⟨input.request, pin.selection.generation, evidence, snapshot⟩
  return (DraftScoped.prepare ports.validation StagingCommitEvidence.commit_id pin.selection.attempt_id input.batch basis trace).and_then
    fun plan => commit_projection database ports input.request plan trace

end Anechoic.AtomPublication.SeparateProcess
