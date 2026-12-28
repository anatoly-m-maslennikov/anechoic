import SpecConsistency
import BehaviorTraits.preserve_native_database_transaction_abort
import BehaviorTraits.settle_operations_without_elapsed_deadlines
import BehaviorTraits.complete_every_solution_branch
import BehaviorTraits.build_on_runtime_triggers
import BehaviorTraits.deliver_every_failure_to_the_caller

open FormalSpec ModelCompiler ActiveEP25 ActiveModelPolicy Anechoic.LocalDatabase

theorem respects_operation_mechanisms (phase : Phase) :
    ∀ mechanism ∈ mechanisms phase,
      permits_without_application_rollback mechanism ∧ permits_without_elapsed_timeout mechanism ∧
        permits_builder_mechanism mechanism := by
  cases phase <;> simp [mechanisms, permits_without_application_rollback,
    permits_without_elapsed_timeout, permits_builder_mechanism]

/-- The authored Solution is an `Except` program rather than the legacy graph.
    Either it terminates with a typed failure or reaches settlement through a
    confirmed pending write and the compiler's typed continuation. -/
theorem complete_control_flow (p : PreparedModelAttempt) (trace : String) (submit : Submit)
    (compile : Compile) (prepare : Prepare) :
    (∃ error, ActiveEP25.build_model p trace submit compile prepare = .error error) ∨
    (∃ pending candidate result,
      settlePlan (pendingPlan p) (submit (pendingPlan p)) trace = .ok pending ∧
      compile p = .ok candidate ∧ settle_after_compile p trace submit prepare candidate = .ok result ∧
      ActiveEP25.build_model p trace submit compile prepare = .ok result) := by
  rw [solution_success_is_real]
  cases valid : eligible p
  · left
    refine ⟨.invalid_input "Expected exact nonempty prepared Project Model inputs", ?_⟩
    simp [ordered_startup, valid]
    rfl
  · cases pending : settlePlan (pendingPlan p) (submit (pendingPlan p)) trace with
    | error error => exact .inl ⟨error, by simp [ordered_startup, valid, pending]; rfl⟩
    | ok receipt =>
      cases compiled : compile p with
      | error error => exact .inl ⟨error, by simp [ordered_startup, valid, pending, compiled]; rfl⟩
      | ok candidate =>
        cases settled : settle_after_compile p trace submit prepare candidate with
        | error error =>
          left
          refine ⟨error, ?_⟩
          simp [ordered_startup, valid, pending, compiled]
          exact settled
        | ok result =>
          right
          refine ⟨receipt, candidate, result, rfl, rfl, settled, ?_⟩
          simp [ordered_startup, valid, pending, compiled]
          exact settled

/-- Public reply traits remain separate from the startup transaction result. -/
def model_compiler_error_policy : ErrorPolicy Failure := CallError.policy

#guard execution_contract.traits.length == 2
