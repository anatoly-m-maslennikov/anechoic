import DraftC217RetainedPublication

namespace Anechoic.C217.Stage1RetainedPublication

open Lean (Json)
open Anechoic.AtomPublication Anechoic.LocalDatabase
open Anechoic.Model.Stage1RetainedRefresh

/-- Proposed C217-owned fresh catalog entry. The foreground row remains
    C211's source of truth for the Project, startup and retained generation. -/
def startupRefreshDDL : SqlStatement :=
  ⟨"CREATE TABLE atom_processor.ops_startup_reprojection (" ++
    "foreground_attempt_id VARCHAR PRIMARY KEY CHECK (length(trim(foreground_attempt_id))>0), " ++
    "projection_job VARCHAR NOT NULL UNIQUE " ++
    "CHECK (length(trim(projection_job))>0), " ++
    "model_sha256 VARCHAR NOT NULL CHECK (regexp_full_match(model_sha256,'[0-9a-f]{64}')), " ++
    "artifact_sha256 VARCHAR NOT NULL CHECK (regexp_full_match(artifact_sha256,'[0-9a-f]{64}')))", []⟩

def completionColumns : List String := ["projection_job", "foreground_attempt_id", "model_sha256", "artifact_sha256"]

def completionRow (selected : Selection) (job artifact : String) : List Json :=
  [job, selected.attempt, selected.effectiveModel, artifact].map Json.str

private def completion (selected : Selection) (job artifact : String) : SqlStatement :=
  ⟨"INSERT INTO atom_processor.ops_startup_reprojection " ++
    "(foreground_attempt_id,projection_job,model_sha256,artifact_sha256) VALUES (?,?,?,?) " ++
    "RETURNING " ++ String.intercalate "," completionColumns,
    [selected.attempt, job, selected.effectiveModel, artifact].map Json.str⟩

def isDigest (value : String) : Bool :=
  value.length == 64 && value.toList.all (fun c => c >= '0' && c <= '9' || c >= 'a' && c <= 'f')

/-- The checked batch writes completion only after coverage, INT/MRT writes
    and transaction-local cleanup. Failure of the last statement also aborts
    publication. Its result is not native commit settlement. No separate
    reporting write follows commit, and this function grants no dispatch. -/
def publishStartupRefresh (selected : Selection) (job effectiveArtifact : String)
    (input : CheckedRefresh) : Except String (List SqlStatement) := do
  unless [job, selected.attempt, selected.generation, selected.startup, selected.scope.project,
      selected.scope.runtime, selected.scope.instanceId, selected.database, selected.storage,
      selected.server, input.projectPath, input.templateRows, input.effectiveViewDDL, input.canonicalLayout.atoms,
      input.canonicalLayout.hashes, input.effectiveLayout.atoms, input.effectiveLayout.hashes].all
      (fun value => !value.trimAscii.isEmpty) &&
      [selected.canonicalModel, selected.canonicalArtifact, selected.effectiveModel, effectiveArtifact].all isDigest &&
      selected.effectiveModel != selected.canonicalModel && effectiveArtifact != selected.canonicalArtifact do
    throw "Expected a complete issued changed startup projection"
  let statements ← rebuildRetained selected input
  return statements ++ [completion selected job effectiveArtifact]

end Anechoic.C217.Stage1RetainedPublication
