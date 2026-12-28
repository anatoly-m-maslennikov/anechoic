import LoaderWire

namespace Anechoic.Programmatic.SourceLoaderWire

open FormalSpec FormalSpec.Api Endpoint

structure StartRequest where
  folder : String
  context : StartExpectation

structure AtomicForegroundBatch where
  scope : RuntimeScope
  watcher_id : String
  generation : String
  previous_generation : Option String
  phase : String
  covered_paths : List String
  observed_effects : List ChangeEffect
  basis : Option String
  covered_since : Option String
  covered_through : Option String

structure WireCommit where
  connection_id : String
  transaction_id : String
  commit_id : String
  deriving DecidableEq

structure WireCommitted where
  format_issues : List String

structure AtomicStageResult where
  batch : AtomicForegroundBatch
  committed : WireCommitted
  database_commit : WireCommit
  projection : ProjectionIdentity

inductive StageError where
  | reported (code : String) (trace : Option String) (additional_errors : List StageError)

structure AtomicStagingReply where
  outcome : Except StageError AtomicStageResult
  warnings : List String
  confirmed_effects : List WireCommit

structure AtomicStartReply where
  registration : Option RegistrationReceipt
  staging : AtomicStagingReply

abbrev StartOwnerReply := RuntimeEndpoint.Reply AtomicStartReply

inductive RegistrationFailure where
  | invalidRequest
  | outcomeUnknown

/-- The existing serialized C211 owner operations. The staging port takes
    admitted context and returns only what C211 reconciled with the issued writer. -/
structure StartOwnerPorts (Watch : Type) where
  registerOnce : StartExpectation → IO (Except RegistrationFailure Watch)
  inventory : Watch → IO (Option (List String))
  stageOnce : Watch → StartExpectation → List String → IO (Option AtomicStagingReply)

def terminalStaging (code : String) : AtomicStagingReply :=
  ⟨.error (.reported code none []), [], []⟩

def startOwner {Watch : Type} (request : StartRequest) (admitted : ProjectBinding)
    (projection : ProjectionIdentity) (ports : StartOwnerPorts Watch) : IO StartOwnerReply := do
  let expected := request.context
  if request.folder != admitted.anechoic_folder || expected.project != admitted ||
      expected.projection != projection then
    return .error (.invalid_input "Invalid loader call")
  let receipt : RegistrationReceipt := ⟨admitted, expected.attempt_id⟩
  match ← ports.registerOnce expected with
  | .error .invalidRequest => return .error (.invalid_input "Invalid loader call")
  | .error .outcomeUnknown => return .ok ⟨none, terminalStaging "start_outcome_unknown"⟩
  | .ok watch =>
    let some paths ← ports.inventory watch
      | return .ok ⟨some receipt, terminalStaging "read_source"⟩
    let some staging ← ports.stageOnce watch expected paths
      | return .ok ⟨some receipt, terminalStaging "start_outcome_unknown"⟩
    return .ok ⟨some receipt, staging⟩

def start_loaders_solution_type {access : FormalSpec.Api.Access}
    (contract : RuntimeEndpoint.Contract access) :=
  ∀ {Watch : Type}, contract.input.parameters → ProjectBinding →
    ProjectionIdentity → StartOwnerPorts Watch → IO contract.output

end Anechoic.Programmatic.SourceLoaderWire
