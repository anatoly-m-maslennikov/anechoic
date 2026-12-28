import DraftC217RetainedPublication

namespace Anechoic.C217.Stage1RetainedPublication

open Lean (Json)
open Anechoic.AtomPublication Anechoic.LocalDatabase
open Anechoic.Model.Stage1RetainedRefresh

/-- Proposed C217-owned fresh catalog entry. The foreground row remains
    C211's source of truth for the Project, startup and retained generation. -/
def startupRefreshDDL : SqlStatement :=
  ⟨"CREATE TABLE atom_processor.ops_startup_reprojection (" ++
    "foreground_attempt_id VARCHAR PRIMARY KEY, projection_job VARCHAR NOT NULL UNIQUE " ++
    "CHECK (length(trim(projection_job))>0), " ++
    "model_sha256 VARCHAR NOT NULL CHECK (regexp_full_match(model_sha256,'[0-9a-f]{64}')), " ++
    "artifact_sha256 VARCHAR NOT NULL CHECK (regexp_full_match(artifact_sha256,'[0-9a-f]{64}')))", []⟩

private def completion (selected : Selection) (job artifact : String) : SqlStatement :=
  ⟨"INSERT INTO atom_processor.ops_startup_reprojection " ++
    "(foreground_attempt_id,projection_job,model_sha256,artifact_sha256) VALUES (?,?,?,?)",
    [selected.attempt, job, selected.effectiveModel, artifact].map Json.str⟩

/-- The checked batch writes completion only after coverage, INT/MRT writes
    and transaction-local cleanup. Failure of the last statement also aborts
    publication. No separate reporting write follows commit. -/
def publishStartupRefresh (selected : Selection) (job effectiveArtifact : String)
    (layout : CheckedLayout) (columns : List Schema.Column) (headings : List String)
    (rules : RetainedRules) : Except String (List SqlStatement) := do
  unless !job.trimAscii.isEmpty && !effectiveArtifact.trimAscii.isEmpty &&
      effectiveArtifact != selected.canonicalArtifact do throw "Expected an issued changed startup projection"
  let statements ← rebuildRetained selected layout columns headings rules
  return statements ++ [completion selected job effectiveArtifact]

end Anechoic.C217.Stage1RetainedPublication
