import BootstrapModelSolution
import OwnedSchemaSolution

namespace Anechoic.BootstrapModel.OwnedReview

open FormalSpec Anechoic.Foreground
open Anechoic.Programmatic (InstalledFramework)
open Anechoic.LocalDatabase (CommitReceipt)
open Anechoic.SchemaInstallation.Owned (PreparedOwner requiredObjects)

structure OwnedBootstrapCommit where
  private mk ::
  request : BootstrapRequest
  schema_transaction_id : String
  schema_commit_id : String
  database_commit : CommitReceipt

def contract (binding : Api.IpcBinding) : Api.IpcContract access where
  binding := binding
  call_scope := .project_runtime_instance
  caller := .only [.component "Engine Runtime"]
  input := .call "bootstrap_model" BootstrapRequest
  output := PipelineReply OwnedBootstrapCommit
  typed_errors := PipelineReply.typed_errors OwnedBootstrapCommit
  side_effects := .from_access (.db .rw)

def solution_type (contract : Api.IpcContract access) : Type :=
  ProjectDatabase → InstalledFramework → PreparedOwner → InstalledModel → WritePort InstalledModel →
    String → contract.input.parameters → contract.output

def admits_owned_schema (database : ProjectDatabase) (installed : InstalledFramework)
    (schema : PreparedOwner) : Bool :=
  let prepared := schema.request
  let owner := prepared.ownership
  let receipt := schema.database_commit
  prepared.schema.scope == database.scope && prepared.schema.schema_version == installed.schemaVersion &&
    owner.projectId == database.scope.project && owner.ownerComponentId == "C213" &&
    owner.writer.ownerComponentId == "C213" && owner.writer.identity == database.writer.connection_id &&
    receipt.connection == database.writer && !receipt.commit_id.trimAscii.isEmpty &&
    receipt.transaction_id == prepared.schema.invocation_id ++ "/schema" && schema.objects == requiredObjects "C213"

def publish_owned_bootstrap (database : ProjectDatabase) (installed : InstalledFramework) (schema : PreparedOwner)
    (bundle : InstalledModel) (writer : WritePort InstalledModel) (trace : String)
    (request : BootstrapRequest) : PipelineReply OwnedBootstrapCommit :=
  if !admits_request database installed request then .failure (.invalid_input "Invalid bootstrap request")
  else if !(admits_owned_schema database installed schema) ||
      bundle.framework_version != installed.version || bundle.model_pin != installed.bootstrapModel then
    .failure (.internal_error .wrong_snapshot trace)
  else
    (submit_write writer database trace (request.invocation_id ++ "/bootstrap") bundle).and_then fun committed =>
    .ok ⟨request, schema.database_commit.transaction_id, schema.database_commit.commit_id, committed⟩

end Anechoic.BootstrapModel.OwnedReview
