import ActiveModelSettlementFixtures

open Anechoic.Programmatic Anechoic.LocalDatabase FormalSpec ModelCompiler ActiveEP25 ActiveModelPolicy
open ActiveModelFixtures

private def run (submit : Submit) (compiler : Compile) (prepare : Prepare) :=
  ActiveEP25.build_model prepared "outer trace" submit compiler prepare

private def unknown (tx : String) (trace := "outer trace") : Failure :=
  .internal_error (.database (.commit_outcome_unknown tx)) trace

private def wrongReceipt (request : TransactionRequest) (transaction : String) : TransactionObservation :=
  .committed ⟨request.connection, transaction, "foreign commit"⟩ (List.replicate (request.rest.length + 1) none)

#guard failure (run (fun request => wrongReceipt request finalTx) (compile true) prepare) (unknown pendingTx)
#guard failure (run (fun request => .committed ⟨{ request.connection with connection_id := "foreign" },
  request.transaction_id, "foreign commit"⟩ (List.replicate (request.rest.length + 1) none)) (compile true) prepare)
  (unknown pendingTx)
#guard failure (run (fun request => .committed ⟨request.connection, request.transaction_id, ""⟩
  (List.replicate (request.rest.length + 1) none)) (compile true) prepare) (unknown pendingTx)
#guard failure (run (fun request => .committed ⟨request.connection, request.transaction_id, "receipt"⟩ [])
  (compile true) prepare) (unknown pendingTx)
#guard failure (run (fun request => if checksPending request then accepted request else wrongReceipt request pendingTx)
  (compile false) refuseReplacement) (unknown finalTx)

#guard failure (run (fun request => .aborted request.connection request.transaction_id "pending abort")
  (compile true) prepare) (.internal_error (.database (.table_write_failed ⟨"canon", "ops_model_attempts"⟩ pendingTx)) "pending abort")

private def compilerRefusal : Failure := .internal_error .compile_failed "compiler unavailable"
#guard failure (run (submitChecked true) (fun _ => .error compilerRefusal) prepare) compilerRefusal
#guard failure (run (submitChecked true) (fun _ => .ok ⟨"", []⟩) prepare) (.internal_error .compile_failed "outer trace")
#guard failure (run (submitChecked true) (compile true) (fun _ => .ok { replacement with projection_artifact := previousArtifact }))
  (.internal_error .compile_failed "outer trace")
#guard failure (ActiveEP25.build_model { prepared with roster := "[]" } "outer trace" (submitChecked false)
  (compile false) refuseReplacement) (.invalid_input "Expected exact nonempty prepared Project Model inputs")

private def withFinal (last : TransactionRequest → TransactionObservation) : Submit := fun request =>
  if checksPending request then accepted request
  else if checksSettlement true request then last request
  else .missing_reply "unexpected plan"

#guard failure (run (withFinal (fun request => .aborted request.connection request.transaction_id "publication abort"
  (some ⟨"canon", "mrt_model"⟩))) (compile true) prepare)
  (.internal_error (.database (.table_write_failed ⟨"canon", "mrt_model"⟩ finalTx)) "publication abort")

private def lostReceipt := run (withFinal (fun _ => .missing_reply "receipt lost")) (compile true) prepare

theorem solution_requires_final_receipt :
    failure lostReceipt (unknown finalTx "receipt lost") = true := by native_decide

#eval do
  match lostReceipt with
  | .error (.internal_error (.database (.commit_outcome_unknown tx)) trace) =>
    IO.println s!"EP25 missing final receipt: commit_outcome_unknown {tx} ({trace})"
  | _ => throw (IO.userError "EP25 lost receipt was not classified as an unknown commit")
