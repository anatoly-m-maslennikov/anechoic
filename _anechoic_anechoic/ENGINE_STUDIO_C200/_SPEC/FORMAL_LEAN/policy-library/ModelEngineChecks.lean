import PilotGuarantees
import ActiveModelSettlementFixtures
import BehaviorTraits.use_declared_model

open Anechoic.Programmatic Anechoic.LocalDatabase FormalSpec ModelCompiler ActiveEP25 ActiveModelPolicy
open ActiveModelFixtures

private def declared_value (model : Option Nat) (_ : Unit) : Option Nat := model

example : uses_declared_model declared_value (fun model _ => model) := by
  intro model key
  rfl

example : ¬ uses_declared_model declared_value (fun _ _ => some 2) := by
  intro uses_model
  have changed := uses_model (some 3) ()
  simp [declared_value] at changed

example : ¬ uses_declared_model declared_value (fun model _ => some (model.getD 2)) := by
  intro uses_model
  have missing := uses_model none ()
  simp [declared_value] at missing

#guard execution_contract.caller.permits "Engine Runtime" && execution_contract.caller.permits "API Backend"
#guard execution_contract.side_effects.contains (.db "canon.ops_model_attempts" .rw)

theorem contract_effects_match_execution (binding : FormalSpec.Api.IpcBinding) :
    (ActiveEP25.Contract.build_model binding).side_effects.database_writes =
      ModelCompiler.execution_contract.side_effects := rfl

example : True := by
  fail_if_success
    have : Compile := fun _ => .ok none
  fail_if_success
    have : Submit := fun _ => .ok ()
  fail_if_success
    have : Except Failure ConfirmedModelPublication := .ok (candidate true)
  trivial

private def run (submit : Submit) (compiler : Compile) (prepare : Prepare) :=
  ActiveEP25.build_model prepared "outer trace" submit compiler prepare

private def summary (value : Except Failure ConfirmedModelPublication) : Option (String × String × String × String) :=
  match value with
  | .ok result => match result.outcome with
    | .retained model => some ("retained", model, previousArtifact, result.commit.transaction_id)
    | .changed _ model artifact => some ("changed", model, artifact, result.commit.transaction_id)
  | .error _ => none

private def retained := summary (run (submitChecked false) (compile false) refuseReplacement)
private def changed := summary (run (submitChecked true) (compile true) prepare)

theorem solution_requires_startup_results :
    (retained == some ("retained", previousModel, previousArtifact, finalTx) &&
    changed == some ("changed", replacementModel, replacementArtifact, finalTx)) = true := by native_decide
#guard checksPending (pendingPlan prepared)
#guard expectedBasis != prepared.input_basis
#guard settlement_effects false == [.db "canon.ops_model_applied" .rw, .db "canon.ops_model_attempts" .rw]
#guard settlement_effects true == [.db "canon.mrt_model" .rw, .db "canon.mrt_resolved_templates" .rw,
  .db "canon.ops_model_applied" .rw, .db "canon.ops_model_attempts" .rw]

#eval IO.println s!"EP25 {ActiveEP25.carrier}\n  retained: {repr retained}\n  replacement: {repr changed}"
