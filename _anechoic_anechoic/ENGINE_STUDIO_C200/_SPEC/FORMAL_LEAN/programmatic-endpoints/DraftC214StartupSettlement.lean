import FormalActivationInputs
import LocalDatabase
import Lean.Data.Json.Printer

namespace Anechoic.StructureStartupReview

open Lean (Json)
open Anechoic.LocalDatabase
open Anechoic.Programmatic (RuntimeScope)

structure StartupPublication where
  scope : RuntimeScope
  startup : String
  database : String
  storage : String
  server : String
  foreground : String
  generation : String
  canonicalModel : String
  canonicalArtifact : String
  model : String
  artifact : String
  projectionJob : Option String

def StartupPublication.pin (input : StartupPublication) : String :=
  input.projectionJob.map (· ++ "/atoms") |>.getD (input.foreground ++ "/stage")

private def guardPublication (input : StartupPublication) : SqlStatement :=
  let foreground := [input.foreground, input.generation, input.startup, input.scope.project, input.scope.runtime,
    input.scope.instanceId, input.database, input.storage, input.server, input.canonicalModel,
    input.canonicalArtifact, input.foreground ++ "/stage"].map Json.str
  let projection := match input.projectionJob with
    | none => "NOT EXISTS (SELECT 1 FROM atom_processor.ops_startup_reprojection WHERE foreground_attempt_id=?)"
    | some _ => "EXISTS (SELECT 1 FROM atom_processor.ops_startup_reprojection WHERE foreground_attempt_id=? " ++
        "AND projection_job=? AND model_sha256=? AND artifact_sha256=?)"
  let bindings := match input.projectionJob with
    | none => [.str input.foreground]
    | some job => [input.foreground, job, input.model, input.artifact].map Json.str
  ⟨"SELECT CASE WHEN count(*)=1 AND EXISTS (SELECT 1 FROM canon.mrt_model HAVING count(*)=1 " ++
    "AND min(basis)=? AND min(sha256(model::VARCHAR))=min(basis)) AND " ++ projection ++
    " THEN true ELSE error('C214 startup projection differs') END FROM anechoic_loader.stg_ops_load_attempts " ++
    "WHERE status='done' AND retained AND attempt_id=? AND generation=? AND startup_id=? AND project_id=? " ++
    "AND runtime_id=? AND instance_id=? AND database_id=? AND storage_id=? AND server_instance=? " ++
    "AND model_sha256=? AND artifact_sha256=? AND stage_transaction_id=? AND generation_no=(SELECT max(generation_no) " ++
    "FROM anechoic_loader.stg_ops_load_attempts WHERE status='done')", [.str input.model] ++ bindings ++ foreground⟩

private def complete (input : StartupPublication) (attempt identity : String) : SqlStatement :=
  let basis := Json.mkObj ([("foreground_attempt", input.foreground), ("generation", input.generation),
    ("canonical_model", input.canonicalModel), ("canonical_artifact", input.canonicalArtifact),
    ("model", input.model), ("artifact", input.artifact), ("publication", input.pin), ("identity_basis", identity)].map
      fun (key, value) => (key, .str value))
  ⟨"INSERT INTO canon.ops_structure_attempts (instance_id,attempt_id,processor,input_basis,status) " ++
    "VALUES (?,?,'structure',?::JSON,'committed')", [.str input.scope.instanceId, .str attempt, .str basis.compress]⟩

/-- The owner supplies the existing snapshot guard and Structure/applied
    writes together. Record the result as the last statement of that batch. -/
def startupPublication (input : StartupPublication) (attempt identity : String)
    (guardedStructureWrites : List SqlStatement) : Except String (List SqlStatement) := do
  let changed := input.model != input.canonicalModel
  unless changed == input.projectionJob.isSome && changed == (input.artifact != input.canonicalArtifact) &&
      input.projectionJob.all (fun job => !job.trimAscii.isEmpty) && !guardedStructureWrites.isEmpty &&
      [attempt,identity,input.model,input.artifact].all (fun value => !value.trimAscii.isEmpty) do
    throw "Expected exact startup projection and Structure inputs"
  return [guardPublication input] ++ guardedStructureWrites ++ [complete input attempt identity]

end Anechoic.StructureStartupReview
