import ActiveEP25
import SolutionImports

namespace ActiveModelPolicy

open FormalSpec ModelCompiler ActiveEP25 Anechoic.LocalDatabase

@[imports]
def imports : SolutionImports :=
  [.db_adapter .ro, .db_adapter .rw]

/-- The declared C213 projection inputs. The admitted startup marker, predecessor
    and Template guards are premises of the transaction, not extra DB grants. -/
def projection_reads : List Access :=
  [.db "atom_processor.mrt_atoms" .ro, .db "atom_processor.ops_parse_atom_issues" .ro]

def pending_effects : List Access := [.db "canon.ops_model_attempts" .rw]

def settlement_effects (changed : Bool) : List Access :=
  (if changed then [.db "canon.mrt_model" .rw, .db "canon.mrt_resolved_templates" .rw] else []) ++
    [.db "canon.ops_model_applied" .rw, .db "canon.ops_model_attempts" .rw]

inductive Phase where
  | pending | compile | prepare_replacement | settle

def mechanisms : Phase → List OperationMechanism
  | .pending | .settle => [.completion_event, .native_db_abort]
  | .compile | .prepare_replacement => [.completion_event]

abbrev Failure := CallError BuildFailure
abbrev Submit := TransactionRequest → TransactionObservation
abbrev Compile := PreparedModelAttempt → Except Failure CompiledStartupModel
abbrev Prepare := CompiledStartupModel → Except Failure PreparedModelReplacement

/-- Expected settlement, using the exact plans and receipt classifier from EP25.
    The callbacks are premises: Lean does not claim that a native transaction ran,
    nor that arbitrary SQL returned by an untrusted compiler has these effects. -/
def settle_after_compile (p : PreparedModelAttempt) (trace : String) (submit : Submit)
    (prepare : Prepare) (candidate : CompiledStartupModel) : Except Failure ConfirmedModelPublication := do
  if candidate.model.isEmpty || candidate.applied_hashes.isEmpty then
    throw (.internal_error .compile_failed trace)
  let (outcome, artifact, writes) ← if candidate.model == p.startup.model then
    pure (ModelSettlement.retained p.startup.model, p.startup.artifact, candidate.applied_hashes)
  else do
    let replacement ← prepare candidate
    if replacement.projection_artifact.isEmpty || replacement.projection_artifact == p.startup.artifact ||
        replacement.model_and_templates.isEmpty then throw (.internal_error .compile_failed trace)
    pure (ModelSettlement.changed p.startup.model candidate.model replacement.projection_artifact,
      replacement.projection_artifact, replacement.model_and_templates ++ candidate.applied_hashes)
  let final := finalPlan p candidate.model artifact writes
  let commit ← settlePlan final (submit final) trace
  return ⟨outcome, commit⟩

def ordered_startup (p : PreparedModelAttempt) (trace : String) (submit : Submit)
    (compile : Compile) (prepare : Prepare) : Except Failure ConfirmedModelPublication := do
  if !eligible p then throw (.invalid_input "Expected exact nonempty prepared Project Model inputs")
  let first := pendingPlan p
  let _ ← settlePlan first (submit first) trace
  let candidate ← compile p
  settle_after_compile p trace submit prepare candidate

end ActiveModelPolicy
