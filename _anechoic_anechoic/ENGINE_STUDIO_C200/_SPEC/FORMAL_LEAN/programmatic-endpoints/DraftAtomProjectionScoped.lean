import AtomProjectionScoped

/-! Draft scoped publication kernel. Parameterize the staging evidence, not the C217 write.
The Active module's `ProjectionBasis` and `Verdict` require a C209 `CommitReceipt`,
which embeds the loader's live connection; they are not wire-data representations. -/
namespace Anechoic.AtomPublication.DraftScoped

open Anechoic.Foreground Anechoic.Programmatic
open Anechoic.Programmatic.Endpoint (AtomProjectionRequest)
open Anechoic.AtomPublication.Scoped (Candidate ScopedCase c213_issue exact_source_guard)
open Anechoic.LocalDatabase (SqlStatement)
open Lean (Json toJson)

/-- RO data; no request or settlement evidence is obtained from native rows. -/
structure Snapshot where
  model_basis : String
  templates_basis : String
  entities : List Anechoic.Model.CompiledEntity
  templates : List ProjectionTemplate
  installed : Option InstalledProjection
  candidates : List Candidate
  /-- Preserve the complete, ordered native row images verbatim. -/
  model_rows : String
  template_rows : String
  fixture_component_id : String

structure Basis (Evidence : Type) where
  request : AtomProjectionRequest
  staged_generation : String
  staging_commit : Evidence
  snapshot : Snapshot

structure ValidationBatch (Evidence : Type) where
  request : AtomProjectionRequest
  staging_commit : Evidence
  model_basis : String
  templates_basis : String
  cases : List ScopedCase

structure Verdict (Evidence : Type) where
  candidate : Candidate
  staging_commit : Evidence
  model_basis : String
  templates_basis : String
  issue : Option String

structure Ports (Evidence : Type) where
  scope_cases : Snapshot → Except String (List ScopedCase)
  validate : ValidationBatch Evidence → Except String (List (Verdict Evidence))
  /-- As in the Active path, this bridge may refuse an unsupported rule. -/
  lower : Basis Evidence → List (Verdict Evidence) → ProjectionMode → Except String ProjectionSqlProgram

/-- Every original path, content, basis and independently computed C213 issue is checked. -/
def complete [BEq Evidence] (basis : Basis Evidence) (cases : List ScopedCase)
    (verdicts : List (Verdict Evidence)) : Bool :=
  let snapshot := basis.snapshot
  let candidates := snapshot.candidates
  candidates.all (fun c => !c.path.trimAscii.isEmpty) &&
    (candidates.map (·.path)).eraseDups.length == candidates.length &&
    cases.length == candidates.length && verdicts.length == candidates.length &&
    cases.all (fun entry => candidates.countP (·.path == entry.candidate.path) == 1 &&
      candidates.contains entry.candidate && entry.component_id == snapshot.fixture_component_id) &&
    (cases.map (·.candidate.path)).eraseDups.length == cases.length &&
    verdicts.all (fun verdict =>
      cases.countP (·.candidate.path == verdict.candidate.path) == 1 &&
      cases.any (fun entry => entry.candidate == verdict.candidate && verdict.issue == c213_issue entry) &&
      verdict.staging_commit == basis.staging_commit &&
      verdict.model_basis == snapshot.model_basis && verdict.templates_basis == snapshot.templates_basis) &&
    (verdicts.map (·.candidate.path)).eraseDups.length == verdicts.length

def admitted_snapshot (request : AtomProjectionRequest) (snapshot : Snapshot) : Bool :=
  snapshot.model_basis == request.model && snapshot.templates_basis == request.model &&
    !snapshot.model_rows.trimAscii.isEmpty && !snapshot.template_rows.trimAscii.isEmpty &&
    !snapshot.fixture_component_id.trimAscii.isEmpty

def exact_basis_guard (snapshot : Snapshot) : SqlStatement :=
  ⟨"SELECT CASE WHEN coalesce((SELECT to_json(list(to_json(m) ORDER BY to_json(m)::VARCHAR)) " ++
    "FROM canon.mrt_model AS m), '[]'::JSON)::VARCHAR IS DISTINCT FROM ?::VARCHAR OR " ++
    "coalesce((SELECT to_json(list(to_json(t) ORDER BY to_json(t)::VARCHAR)) " ++
    "FROM canon.mrt_resolved_templates AS t), '[]'::JSON)::VARCHAR IS DISTINCT FROM ?::VARCHAR " ++
    "THEN error('Installed Model or Templates changed') ELSE true END;",
    [toJson snapshot.model_rows, toJson snapshot.template_rows]⟩

private def verdict_image (verdict : Verdict Evidence) : Json :=
  Json.mkObj [("path", toJson verdict.candidate.path),
    ("code", verdict.issue.map (fun _ => toJson "instance_invalid") |>.getD .null),
    ("message", verdict.issue.map toJson |>.getD .null)]

def exact_verdict_guard (verdicts : List (Verdict Evidence)) : SqlStatement :=
  ⟨"WITH expected AS (SELECT unnest(row) FROM (SELECT unnest(json_transform_strict(?::JSON, " ++
    "'[{\"path\":\"VARCHAR\",\"code\":\"VARCHAR\",\"message\":\"VARCHAR\"}]')) AS row)) " ++
    "SELECT CASE WHEN (SELECT count(*) FROM expected) <> (SELECT count(*) FROM temp.main.c217_attempts) " ++
    "OR EXISTS (SELECT 1 FROM expected AS e FULL OUTER JOIN temp.main.c217_attempts AS a ON e.path = a.path " ++
    "WHERE e.path IS NULL OR a.path IS NULL OR e.code IS DISTINCT FROM a.code " ++
    "OR e.message IS DISTINCT FROM a.message) " ++
    "THEN error('Projection outcomes disagree with verified C213 verdicts') ELSE true END;",
    [toJson (toJson (verdicts.map verdict_image)).compress]⟩

def guarded_statements (columns : List Schema.Column) (retained : RetainedStage)
    (snapshot : Snapshot) (verdicts : List (Verdict Evidence)) (mode : ProjectionMode)
    (program : ProjectionSqlProgram) : Except String (List SqlStatement) := do
  let statements ← projection_statements columns snapshot.model_basis retained mode program snapshot.templates
  let guarded := statements.take 3 ++ [exact_source_guard snapshot.candidates, exact_basis_guard snapshot] ++
    statements.drop 3
  let prior_steps := guarded.takeWhile (·.sql != publish_rows_and_rejections.sql)
  unless prior_steps.length < guarded.length do throw "Missing publication boundary"
  return prior_steps ++ [exact_verdict_guard verdicts] ++ guarded.drop prior_steps.length

/-- The scoped adapter supplies C213 cases, not authored Lean evaluation. Preserve the
Active validation, layout/mode selection, and single guarded transaction plan. -/
def prepare [BEq Evidence] (ports : Ports Evidence) (commit_id : Evidence → String)
    (attempt_id : String) (staging : StagingReceipt) (basis : Basis Evidence) (trace : String) :
    PipelineReply (String × List SqlStatement) := Id.run do
  let snapshot := basis.snapshot
  unless basis.staged_generation == basis.request.anechoicGeneration &&
      basis.staged_generation == staging.generation && admitted_snapshot basis.request snapshot do
    return .failure (.internal_error .wrong_snapshot trace)
  let .ok cases := ports.scope_cases snapshot
    | return .failure (.internal_error (.projection_rule_unavailable "Unsupported scoped validation rule") trace)
  let batch : ValidationBatch Evidence := ⟨basis.request, basis.staging_commit,
    snapshot.model_basis, snapshot.templates_basis, cases⟩
  let .ok verdicts := ports.validate batch
    | return .failure (.internal_error (.projection_rule_unavailable "C213 validation unavailable") trace)
  unless complete basis cases verdicts do
    return .failure (.internal_error (.projection_rule_unavailable "Incomplete or unverified C213 coverage") trace)
  let columns_and_mode := do
    let columns ← Schema.columns snapshot.entities (snapshot.templates.flatMap ProjectionTemplate.column_headings)
    let mode ← projection_mode (Schema.create_table columns) snapshot.model_basis staging snapshot.installed
    return (columns, mode)
  let .ok (columns, mode) := columns_and_mode
    | return .failure (.internal_error (.projection_shape "Unsupported scoped projection shape") trace)
  let .ok program := ports.lower basis verdicts mode
    | return .failure (.internal_error (.projection_rule_unavailable "Scoped SQL lowering unavailable") trace)
  let retained : RetainedStage := ⟨attempt_id, basis.staged_generation, commit_id basis.staging_commit⟩
  let .ok statements := guarded_statements columns retained snapshot verdicts mode program
    | return .failure (.internal_error (.projection_shape "Scoped publication plan refused") trace)
  return .ok (program.generation, statements)

end Anechoic.AtomPublication.DraftScoped
