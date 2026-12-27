import DraftC217Publication
import atom_validation_fixtures

open Anechoic.AtomPublication Anechoic.AtomPublication.SeparateProcess
open Anechoic.AtomPublication.Scoped (Candidate ScopedCase c213_issue exact_source_guard)
open Anechoic.Foreground Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.LocalDatabase (Connection CommitReceipt ReadRequest SqlStatement TransactionRequest DatabaseReply)
open Lean (toJson)

private def selection : StagingSelection := ⟨⟨"project", "runtime", "instance"⟩, "attempt", "generation"⟩
private def batch : StagingReceipt :=
  { scope := selection.scope, loader := .anechoic, watcher := "watcher", generation := selection.generation,
    previousGeneration := none, coveredPaths := ["atoms"], effects := [], parseIssues := [], phase := .foreground }
private def start : StagingCommitEvidence := ⟨"C211-issued", "attempt/start", "observed-start"⟩
private def stage : StagingCommitEvidence := ⟨"C211-issued", "attempt/stage", "observed-stage"⟩
private def evidence : StagingSettlement := ⟨selection, stage, [start, stage]⟩
private def pin : IssuedStagePin := ⟨selection, ⟨"/project/db", "server", "C211-issued"⟩, batch⟩
private def database : ProjectDatabase := ⟨selection.scope, ⟨⟨"/project/db"⟩, "server", "C217-RW"⟩⟩
private def reader : Connection .ro := ⟨⟨"/project/db"⟩, "server", "C217-RO"⟩
private def input : SeparateProcess.ProjectionInput :=
  ⟨⟨selection.scope, "job", "generation", "manifest", "basis", some "v0.6"⟩, selection, batch, evidence⟩

private def candidate : Candidate := ⟨"atoms/one.md", "one.md", "{\"Identity\":\"source\"}", "{\"Summary\":\"Original\"}"⟩
private def entry : ScopedCase :=
  ⟨candidate, .decision, "C217", Anechoic.AtomValidationFixtures.entity_model Anechoic.Model.decision_template.ref,
    Anechoic.AtomValidationFixtures.fixture {
      template := some "decision", version := toJson (1 : Nat), include_id := true,
      id := some #[.str "AN-S-100"] }, none, none⟩
private def snapshot : DraftScoped.Snapshot :=
  ⟨"basis", "basis", (Anechoic.Model.validate_model_entity entry.entity).toOption.toList,
    [⟨["decision"], ["Summary", "Decision"], []⟩], none, [candidate], "[{\"basis\":\"basis\"}]",
    "[{\"basis\":\"basis\",\"type\":\"decision\"}]", "C217"⟩

private def verdict : DraftScoped.Verdict StagingCommitEvidence := ⟨candidate, stage, "basis", "basis", c213_issue entry⟩
private def program : ProjectionSqlProgram :=
  ⟨"basis", "observed-stage", .install, "projected", ⟨"prepare", []⟩, []⟩
private def read_exact (query : ReadRequest) : Option (RetainedObservation DraftScoped.Snapshot) :=
  if query.connection == reader && query.statement.parameters == [toJson "attempt", toJson "generation"] &&
      query.statement.sql.contains "WHERE attempt_id = ? AND generation = ? AND status = 'done' AND retained" &&
      query.statement.sql.contains "valid_from <= generation_no AND (valid_until IS NULL OR generation_no < valid_until)" &&
      query.statement.sql.contains "SELECT count(*) FROM selected" && !query.statement.sql.contains "LIMIT" &&
      query.statement.sql.contains "canon.mrt_model" && query.statement.sql.contains "canon.mrt_resolved_templates" then
    some ⟨selection, 1, snapshot⟩
  else none

private def images (steps : List SqlStatement) := steps.map fun statement => (statement.sql, statement.parameters)
private def commit_exact (request : TransactionRequest) : DatabaseReply CommitReceipt :=
  let checked := do
    let columns ← Schema.columns snapshot.entities (snapshot.templates.flatMap ProjectionTemplate.column_headings)
    let base ← projection_statements columns "basis" ⟨"attempt", "generation", "observed-stage"⟩ .install program snapshot.templates
    let (before, after) := (base.takeWhile (·.sql != publish_rows_and_rejections.sql),
      base.dropWhile (·.sql != publish_rows_and_rejections.sql))
    let expected := before.take 3 ++ [exact_source_guard [candidate], DraftScoped.exact_basis_guard snapshot] ++
      before.drop 3 ++ [DraftScoped.exact_verdict_guard [verdict]] ++ after
    pure (request.connection == database.writer && request.transaction_id == "job/projection" &&
      !after.isEmpty && images (request.first :: request.rest) == images expected)
  if (checked : Except String Bool).toOption == some true then
    ⟨.done, .ok ⟨request.connection, request.transaction_id, "observed-projection"⟩, []⟩
  else ⟨.done, .error ⟨.invalid_input "Wrong guarded write", []⟩, []⟩

private def ports : SeparateProcess.Ports where
  read_snapshot := read_exact
  validation := {
    scope_cases := fun selected => if selected.candidates == [candidate] then .ok [entry] else .error "changed source"
    validate := fun observed =>
      if observed.request == input.request && observed.staging_commit == stage &&
          observed.model_basis == "basis" && observed.templates_basis == "basis" then .ok [verdict]
      else .error "unbound validation"
    lower := fun basis verdicts mode =>
      if basis.request == input.request && basis.staged_generation == "generation" && basis.staging_commit == stage &&
          verdicts.map (·.staging_commit) == [stage] && mode == .install then .ok program
      else .error "unbound lowering" }
  commit := commit_exact

private def run (value := input) (bindings := ports) (issued := pin) (owner := database) (ro := reader) :=
  publish owner ro issued bindings "trace" value

private def rejected (value : SeparateProcess.ProjectionInput) : Bool :=
  match (run value).result with
  | .error ⟨.invalid_input _, []⟩ => true
  | _ => false

#guard rejected { input with selection := { selection with generation := "newer" } } &&
  rejected { input with selection := { selection with attempt_id := "different" } } &&
  rejected { input with selection := { selection with scope := { selection.scope with instanceId := "other" } } } &&
  rejected { input with batch := { batch with previousGeneration := some "foreign" } } &&
  rejected { input with settlement := { evidence with selection := { selection with generation := "newer" } } } &&
  rejected { input with settlement := { evidence with confirmed_effects := [stage, start] } } &&
  rejected { input with settlement := { evidence with database_commit := { stage with commit_id := "substituted" } } } &&
  rejected { input with settlement := { evidence with confirmed_effects := [] } } &&
  rejected { input with settlement := { evidence with confirmed_effects := [{ start with commit_id := " " }, stage] } }

#guard (run (issued := { pin with writer := { pin.writer with connection_id := "foreign" } })).result.isOk == false &&
  !(run (issued := { pin with writer := { pin.writer with path := "/other/db" } })).result.isOk &&
  !(run (issued := { pin with writer := { pin.writer with server_instance := "other" } })).result.isOk &&
  !(run (ro := { reader with server_instance := "other" })).result.isOk &&
  !(run (ro := { reader with connection_id := database.writer.connection_id })).result.isOk &&
  !(run (bindings := { ports with read_snapshot := fun _ => some ⟨{ selection with generation := "newer" }, 1, snapshot⟩ })).result.isOk &&
  !(run (bindings := { ports with read_snapshot := fun _ => some ⟨selection, 2, snapshot⟩ })).result.isOk

#guard Id.run do
  let with_validation := fun validation => run (bindings := { ports with validation })
  let changed := { candidate with content := "changed" }
  let invalid := { entry with input := Anechoic.AtomValidationFixtures.fixture {
    template := some "decision", version := toJson (0 : Nat), include_id := true, id := some #[.str "AN-S-100"] } }
  let basis : DraftScoped.Basis StagingCommitEvidence := ⟨input.request, "generation", stage, snapshot⟩
  return !(with_validation { ports.validation with scope_cases := fun _ => .error "unsupported" }).result.isOk &&
    !(with_validation { ports.validation with validate := fun _ => .ok [] }).result.isOk &&
    !(with_validation { ports.validation with validate := fun _ => .ok [verdict, verdict] }).result.isOk &&
    !(with_validation { ports.validation with validate := fun _ => .ok [{ verdict with candidate := changed }] }).result.isOk &&
    !(with_validation { ports.validation with validate := fun _ => .ok [{ verdict with model_basis := "other" }] }).result.isOk &&
    !(with_validation { ports.validation with validate := fun _ => .ok [{ verdict with staging_commit := start }] }).result.isOk &&
    !(with_validation { ports.validation with lower := fun _ _ _ => .ok { program with staging_commit_id := "other" } }).result.isOk &&
    !(run (bindings := { ports with read_snapshot := fun _ => some ⟨selection, 1, { snapshot with templates_basis := "other" }⟩ })).result.isOk &&
    c213_issue invalid != none && DraftScoped.complete basis [invalid] [{ verdict with issue := c213_issue invalid }] &&
    !DraftScoped.complete basis [invalid] [{ verdict with issue := none }] &&
    !DraftScoped.complete basis [{ entry with component_id := "foreign" }] [verdict] &&
    (exact_source_guard [candidate]).parameters != (exact_source_guard [changed]).parameters

#guard Id.run do
  let reply := _root_.run
  let .ok published := reply.result | return false
  let refused := run (bindings := { ports with commit := fun _ => ⟨.done, .error ⟨.invalid_input "refused", []⟩, []⟩ })
  let mismatch := run (bindings := { ports with commit := fun request =>
    ⟨.done, .ok ⟨request.connection, "other/projection", "unrelated"⟩, []⟩ })
  let unknown := run (bindings := { ports with commit := fun request =>
    ⟨.done, .error ⟨.internal_error (.database (.commit_outcome_unknown request.transaction_id)) "trace", []⟩, []⟩ })
  return published.publication.request == input.request && published.publication.generation == "projected" &&
    published.publication.publisher == .atomProjection && published.database_commit.connection == database.writer &&
    published.database_commit.transaction_id == "job/projection" &&
    reply.confirmed_effects.map (·.commit_id) == ["observed-projection"] &&
    !refused.result.isOk && !refused.is_unknown && refused.confirmed_effects.isEmpty &&
    mismatch.is_unknown && mismatch.confirmed_effects.isEmpty && unknown.is_unknown && unknown.confirmed_effects.isEmpty

#guard Id.run do
  let .ok columns := Schema.columns snapshot.entities (snapshot.templates.flatMap ProjectionTemplate.column_headings)
    | return false
  let prior : AtomProjectionCommit := ⟨input.request, .atomProjection, "prior"⟩
  let layout := Schema.create_table columns
  let prepare_on := fun definition =>
    let source := { snapshot with installed := some ⟨some prior, definition⟩ }
    let basis : DraftScoped.Basis StagingCommitEvidence := ⟨input.request, "generation", stage, source⟩
    let validation := { ports.validation with lower := fun _ _ mode =>
      if mode == .reconcile then (Except.ok { program with mode }) else (Except.error "Wrong layout mode") }
    DraftScoped.prepare validation StagingCommitEvidence.commit_id "attempt" batch basis "trace"
  let .ok (_, steps) := (prepare_on layout).result | return false
  return !steps.any (fun step => step.sql.contains "DROP TABLE atom_processor.mrt_atoms") &&
    !(prepare_on "stale layout").result.isOk
