import ActiveModelPolicy

open FormalSpec ModelCompiler ActiveEP25 ActiveModelPolicy Anechoic.LocalDatabase

run_cmd do
  check_endpoint_function ``ActiveEP25.build_model
    (ActiveEP25.Contract.build_model ⟨.unix_domain_socket, "", ""⟩).input.endpoint
  check_imports_definition ``ActiveModelPolicy.imports

theorem solution_imports_respect_contract :
    ActiveModelPolicy.imports.within ActiveEP25.Contract.access = true := by decide

theorem pending_respects_contract :
    ∀ write ∈ pending_effects, write ∈ execution_contract.side_effects := by
  simp [pending_effects, execution_contract, ModelCompiler.Contract.access, Api.SideEffects.database_writes]

theorem solution_respects_db_scope :
    ∀ read ∈ projection_reads, read ∈ execution_contract.access := by
  simp [projection_reads, execution_contract, ModelCompiler.Contract.access, Api.Access.database_reads]

theorem solution_respects_contract_effects (changed : Bool) :
    ∀ write ∈ settlement_effects changed, write ∈ execution_contract.side_effects := by
  cases changed <;> simp [settlement_effects, execution_contract, ModelCompiler.Contract.access,
    Api.SideEffects.database_writes]

theorem solution_uses_contract_input : execution_contract.input = BuildModelCommand := rfl

theorem solution_uses_contract_output :
    execution_contract.output = CallReply (CallError BuildFailure) ManifestWarning Access := rfl

theorem solution_success_is_real (p : PreparedModelAttempt) (trace : String) (submit : Submit)
    (compile : Compile) (prepare : Prepare) :
    ActiveEP25.build_model p trace submit compile prepare = ordered_startup p trace submit compile prepare := rfl

theorem solution_requires_commit_evidence (plan : TransactionRequest)
    (observed : TransactionObservation) (trace : String) (commit : CommitReceipt)
    (confirmed : settlePlan plan observed trace = .ok commit) :
    ∃ result, classify_transaction_result plan observed = some (.ok result) ∧ result.receipt = commit := by
  change (match classify_transaction_result plan observed with
    | some (.ok result) => .ok result.receipt
    | some (.error (.invalid_input message)) => .error (.invalid_input message)
    | some (.error (.internal_error (.database cause) atTrace)) => .error (.internal_error (.database cause) atTrace)
    | some (.error (.internal_error (.transaction_aborted tx) atTrace)) =>
        .error (.internal_error (.database (.table_write_failed ⟨"canon", "ops_model_attempts"⟩ tx)) atTrace)
    | _ => .error (.internal_error (.database (.commit_outcome_unknown plan.transaction_id)) trace)
    : Except Failure CommitReceipt) = _ at confirmed
  split at confirmed <;> simp_all

theorem failed_pending_is_terminal (p : PreparedModelAttempt) (trace : String) (submit : Submit)
    (compile : Compile) (prepare : Prepare) (error : Failure) (valid : eligible p = true)
    (failed : settlePlan (pendingPlan p) (submit (pendingPlan p)) trace = .error error) :
    ActiveEP25.build_model p trace submit compile prepare = .error error := by
  rw [solution_success_is_real]
  simp [ordered_startup, valid, failed]
  rfl

theorem failed_compilation_is_terminal (p : PreparedModelAttempt) (trace : String) (submit : Submit)
    (compile : Compile) (prepare : Prepare) (error : Failure) (commit : CommitReceipt) (valid : eligible p = true)
    (pending : settlePlan (pendingPlan p) (submit (pendingPlan p)) trace = .ok commit)
    (failed : compile p = .error error) :
    ActiveEP25.build_model p trace submit compile prepare = .error error := by
  rw [solution_success_is_real]
  simp [ordered_startup, valid, pending, failed]
  rfl
