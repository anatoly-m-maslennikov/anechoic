import DraftAtomProjectionScoped

namespace Anechoic.AtomPublication.SeparateProcess

open Anechoic.Foreground Anechoic.Programmatic
open Anechoic.Programmatic.Endpoint (AtomProjectionRequest)
open Anechoic.LocalDatabase (Connection ReadRequest)
open Lean (toJson)

structure StagingSelection where
  scope : RuntimeScope
  attempt_id : String
  generation : String
  deriving DecidableEq, Repr

/-- Observed EP38 receipt data, not a C209 connection or an issued database receipt. -/
structure StagingCommitEvidence where
  connection_id : String
  transaction_id : String
  commit_id : String
  deriving DecidableEq, Repr

structure StagingSettlement where
  selection : StagingSelection
  database_commit : StagingCommitEvidence
  confirmed_effects : List StagingCommitEvidence

structure ProjectionInput where
  request : AtomProjectionRequest
  selection : StagingSelection
  batch : StagingReceipt
  settlement : StagingSettlement

/-- Runtime holds these admissions independently of the observed EP38 effects.
`StartupWriter` is identity data only, including the admitted storage and native server. -/
structure IssuedStagePin where
  selection : StagingSelection
  writer : StartupWriter
  batch : StagingReceipt

structure RetainedObservation (Snapshot : Type) where
  selection : StagingSelection
  retained_count : Nat
  snapshot : Snapshot

/-- Read only on the admitted C217 connection. Project/Runtime/instance select that
connection, not a name inside the per-Project staging tables. The attempt and generation
are SQL parameters. Read all candidate and Model/Template row images at once. -/
def retained_read (reader : Connection .ro) (key : StagingSelection) : ReadRequest :=
  ⟨reader, ⟨"WITH selected AS (SELECT attempt_id, generation, generation_no " ++
    "FROM anechoic_loader.stg_ops_load_attempts WHERE attempt_id = ? AND generation = ? AND status = 'done' AND retained), " ++
    "stage AS (SELECT filepath AS path, filename, header::VARCHAR AS header, content::VARCHAR AS content " ++
    "FROM anechoic_loader.stg_atoms CROSS JOIN selected " ++
    "WHERE valid_from <= generation_no AND (valid_until IS NULL OR generation_no < valid_until)) " ++
    "SELECT (SELECT count(*) FROM selected), (SELECT min(attempt_id) FROM selected), " ++
    "(SELECT min(generation) FROM selected), " ++
    "coalesce((SELECT to_json(list(to_json(m) ORDER BY to_json(m)::VARCHAR)) FROM canon.mrt_model AS m), '[]'::JSON)::VARCHAR, " ++
    "coalesce((SELECT to_json(list(to_json(t) ORDER BY to_json(t)::VARCHAR)) FROM canon.mrt_resolved_templates AS t), '[]'::JSON)::VARCHAR, " ++
    "coalesce((SELECT to_json(list(stage ORDER BY path)) FROM stage), '[]'::JSON)::VARCHAR, " ++
    "(SELECT sql FROM duckdb_tables() WHERE database_name = current_database() " ++
    "AND schema_name = 'atom_processor' AND table_name = 'mrt_atoms');", [toJson key.attempt_id, toJson key.generation]⟩⟩

/-- The two effects are independently observed, not built from the expected IDs. -/
def exact_staging (pin : IssuedStagePin) (settlement : StagingSettlement) : Bool :=
  let matches_effect (receipt : StagingCommitEvidence) (suffix : String) :=
    receipt.connection_id == pin.writer.connection_id && receipt.transaction_id == pin.selection.attempt_id ++ suffix &&
      !receipt.commit_id.trimAscii.isEmpty
  settlement.selection == pin.selection && !pin.writer.connection_id.trimAscii.isEmpty &&
    match settlement.confirmed_effects with
    | [start, stage] => matches_effect start "/start" && matches_effect stage "/stage" && stage == settlement.database_commit
    | _ => false

/-- Admit before reading; a C211 handle never exists here. -/
def admits_selection (database : ProjectDatabase) (reader : Connection .ro) (pin : IssuedStagePin)
    (input : ProjectionInput) : Bool :=
  let key := pin.selection
  input.selection == key && exact_staging pin input.settlement &&
    key.scope == database.scope && key.scope == input.request.scope &&
    key.generation == input.request.anechoicGeneration && input.batch == pin.batch &&
    input.batch.scope == key.scope && input.batch.generation == key.generation && input.batch.loader == .anechoic &&
    (!input.request.bootstrapVersion.isSome || input.batch.phase == .foreground) &&
    [key.scope.project, key.scope.runtime, key.scope.instanceId, key.attempt_id, key.generation,
      input.request.jobId, input.request.manifest, input.request.model].all (fun field => !field.trimAscii.isEmpty) &&
    database.writer.database.path == pin.writer.path && database.writer.server_instance == pin.writer.server_instance &&
    reader.matches database.writer.database database.writer.server_instance &&
    database.writer.matches database.writer.database database.writer.server_instance &&
    reader.connection_id != database.writer.connection_id && reader.connection_id != pin.writer.connection_id &&
    database.writer.connection_id != pin.writer.connection_id

/-- C209 admission supplies the scoped C217-only reader/writer. The adapter decodes
selection from that scope and the returned attempt/generation, and must not copy it
from expected parameters. A successful RO read does not produce settlement evidence. -/
def select_snapshot (database : ProjectDatabase) (reader : Connection .ro) (pin : IssuedStagePin)
    (input : ProjectionInput) (read : ReadRequest → Option (RetainedObservation Snapshot)) :
    Option (Snapshot × StagingCommitEvidence) := do
  if admits_selection database reader pin input then
    let observed ← read (retained_read reader pin.selection)
    if observed.selection = pin.selection ∧ observed.retained_count = 1 then
      some (observed.snapshot, input.settlement.database_commit)
    else none
  else none

/-- The only successful path retains the exact observed receipt and native RO result. -/
theorem no_substitution (database : ProjectDatabase) (reader : Connection .ro) (pin : IssuedStagePin)
    (input : ProjectionInput) (read : ReadRequest → Option (RetainedObservation Snapshot))
    (snapshot : Snapshot) (receipt : StagingCommitEvidence)
    (accepted : select_snapshot database reader pin input read = some (snapshot, receipt)) :
    admits_selection database reader pin input = true ∧ receipt = input.settlement.database_commit ∧
      ∃ observed, read (retained_read reader pin.selection) = some observed ∧ observed.selection = pin.selection ∧
        observed.retained_count = 1 ∧ observed.snapshot = snapshot := by
  simp only [select_snapshot] at accepted
  split at accepted
  next admitted =>
    cases h : read (retained_read reader pin.selection) with
    | none => simp [h] at accepted
    | some observed =>
      rw [h] at accepted
      change (if observed.selection = pin.selection ∧ observed.retained_count = 1 then
        some (observed.snapshot, input.settlement.database_commit) else none) = _ at accepted
      split at accepted
      next retained =>
        obtain ⟨hs, hr⟩ := Prod.mk.inj (Option.some.inj accepted)
        exact ⟨admitted, hr.symm, observed, rfl, retained.1, retained.2, hs⟩
      next => simp at accepted
  next => simp at accepted

end Anechoic.AtomPublication.SeparateProcess
