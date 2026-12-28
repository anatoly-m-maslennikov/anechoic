import ActiveModelFixtures

namespace ActiveModelFixtures

open FormalSpec ActiveEP25 ActiveModelPolicy Anechoic.LocalDatabase

def accepted (request : TransactionRequest) : TransactionObservation :=
  .committed ⟨request.connection, request.transaction_id, "commit:" ++ request.transaction_id⟩
    (List.replicate (request.rest.length + 1) none)

def submitChecked (changed : Bool) : Submit := fun request =>
  if checksPending request || checksSettlement changed request then accepted request
  else .missing_reply "unexpected plan"

def compile (changed : Bool) : Compile := fun _ => .ok (candidate changed)

def prepare : Prepare := fun _ => .ok replacement

def refuseReplacement : Prepare := fun _ => .error (.invalid_input "retained must not prepare replacement")

def failure (result : Except Failure ConfirmedModelPublication) (expected : Failure) : Bool :=
  match result, expected with
  | .error (.invalid_input actual), .invalid_input expected => actual == expected
  | .error (.internal_error .compile_failed actual), .internal_error .compile_failed expected => actual == expected
  | .error (.internal_error (.database actual) trace), .internal_error (.database expected) atTrace =>
      actual == expected && trace == atTrace
  | _, _ => false

end ActiveModelFixtures
