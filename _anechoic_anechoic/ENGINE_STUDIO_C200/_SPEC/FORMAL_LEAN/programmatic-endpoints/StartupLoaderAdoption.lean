import LoaderStartOwnerDraft
import DraftC201FinalStartupProjection

namespace Anechoic.Programmatic.SourceLoaderWire.StartupAdoption

open Anechoic.LocalDatabase (DatabasePath)
open DatabaseStartupReview

/-- Private owner correlation. The foreground keeps the initial Model and artifact,
    logical database, startup, attempt and generation, even after activation. The
    original registration also pins the database path and the watcher. -/
structure Binding where
  launch : String
  registration : RegistrationReceipt
  foreground : ForegroundSelection
  deriving BEq

inductive Activation where
  | initial
  | changed (job publication : String) (projection : ProjectionIdentity)
  deriving BEq

/-- Identity-only startup basis issued by C201 after it verifies the final
    publication, exact C214 commit, and both owner bindings while intake is held.
    No owner opening, credential, or live handle crosses this boundary. -/
structure PreparedBasis where
  binding : Binding
  activation : Activation
  publication : String
  structureAttempt : String
  structureBasis : String
  deriving BEq

/-- A positive observation of the C211 transition on the prepared basis, not a
    dispatch acknowledgment, an EP38 receipt, a C217 row, or a credential. -/
structure AdoptionEvidence where
  prepared : PreparedBasis

inductive AdoptionObservation where
  | pending
  | refused (binding : Binding)
  | unknown (binding : Binding)
  | stopped (binding : Binding)
  | adopted (evidence : AdoptionEvidence)

inductive AdoptionAssessment where
  | pending | refused | unknown | stopped | uncorrelated | matched
  deriving BEq

def assessAdoption (expected : PreparedBasis) (observed : AdoptionObservation) : AdoptionAssessment :=
  match observed with
  | .pending => .pending
  | .refused b => if b == expected.binding then .refused else .uncorrelated
  | .unknown b => if b == expected.binding then .unknown else .uncorrelated
  | .stopped b => if b == expected.binding then .stopped else .uncorrelated
  | .adopted proof => if proof.prepared == expected then .matched else .uncorrelated

private def Binding.matchesStart (binding : Binding) (start : StartExpectation) : Bool :=
  let original := binding.foreground
  let project := binding.registration.project
  let scope := original.scope
  start.matches project && binding.registration.attempt_id == start.attempt_id &&
    original.attempt == start.attempt_id && original.generation == start.foreground_generation &&
    original.model == start.projection.model && original.artifact == start.projection.artifact &&
    scope.project == project.scope.project && scope.runtime == project.scope.runtime &&
    scope.instance_id == project.scope.instanceId && scope.storage == project.storage_id &&
    scope.server == project.server_instance && project.database.valid &&
    [binding.launch, original.startup, scope.project, scope.runtime, scope.instance_id,
      scope.database, scope.storage, scope.server].all (fun value => !value.trimAscii.isEmpty)

/-- Trusted input from independent artifact admission: executable, exact identity,
    and retained startup/registration to which the check applies. The request and
    the C217 settlement carry no such authority. -/
structure CheckedProgram (Program : Type) where
  binding : Binding
  projection : ProjectionIdentity
  executable : Program

/-- Independently issued pins of the already authorized C217 operation. These
    are identifiers, not a `Connection .rw`, writer grant, or SQL request. -/
structure RefreshIssue where
  job : String
  database : DatabasePath
  server : String
  storage : String
  writer_id : String
  transaction_id : String

/-- C217's owner-reconciled native commit and selection decoded from the exact
    final completion slot. `WireCommit` carries identifiers only. Dispatch,
    the task's application success, or a RO row alone cannot supply this. -/
structure RefreshCommit where
  selection : ReprojectionOutcome
  receipt : WireCommit

/-- Private startup continuation on the existing C201↔C211 `loader_ipc`
    boundary. It has no endpoint/tool identity and creates no listener, EP38
    redispatch, new registration, or capture. EP23/EP38/EP39 are unchanged. -/
structure AdoptionRequest where
  prepared : PreparedBasis

/-- Owner verification inputs, not decoded from the request. `prepared` is the
    separately issued C201 prerequisite for this one continuation, not another
    control message. All startup observations are retained from before release;
    C211 neither reopens tools nor repeats latest-STG reads or owner work. -/
structure Inputs (Program : Type) where
  foreground : Option ObservedForeground
  model : StartupModelOutcome
  issuedRefresh : Option RefreshIssue
  committedRefresh : Option RefreshCommit
  finalProgram : Option (CheckedProgram Program)
  prepared : Option PreparedBasis

private def RefreshCommit.matches (binding : Binding) (target : ForegroundSelection)
    (issued : RefreshIssue) (committed : RefreshCommit) : Bool :=
  let result := committed.selection
  let project := binding.registration.project
  let receipt := committed.receipt
  !issued.job.trimAscii.isEmpty && result.job == issued.job &&
    result.canonical == binding.foreground && result.effective == target &&
    issued.database == project.database && issued.server == project.server_instance &&
    issued.storage == project.storage_id && !issued.writer_id.trimAscii.isEmpty &&
    result.publication == issued.transaction_id && result.publication == issued.job ++ "/atoms" &&
    result.publication != binding.foreground.attempt ++ "/stage" &&
    receipt.connection_id == issued.writer_id && receipt.transaction_id == issued.transaction_id &&
    !receipt.commit_id.trimAscii.isEmpty

inductive ActiveProgram (Program : Type) where
  | initial
  | changed (job publication : String) (projection : ProjectionIdentity) (program : Program)

private def ActiveProgram.activation : ActiveProgram Program → Activation
  | .initial => .initial
  | .changed job publication projection _ => .changed job publication projection

private def checkedActivation (binding : Binding) (inputs : Inputs Program) : Option (ActiveProgram Program) := do
  match ← projectionAfterStartupModel binding.foreground .observing inputs.foreground inputs.model with
  | .retainCanonical _ =>
    if inputs.issuedRefresh.isNone && inputs.committedRefresh.isNone && inputs.finalProgram.isNone then
      some .initial
    else none
  | .reprojectRetained target =>
    let issued ← inputs.issuedRefresh
    let committed ← inputs.committedRefresh
    let checked ← inputs.finalProgram
    let expected : ProjectionIdentity := ⟨target.model, target.artifact⟩
    if RefreshCommit.matches binding target issued committed && checked.binding == binding &&
        checked.projection == expected then
      some (.changed issued.job committed.selection.publication expected checked.executable)
    else none

inductive Phase (Program : Type) where
  | held
  | openWith (program : ActiveProgram Program) (prepared : PreparedBasis) (firstDispatched : Bool)
  | refused | unknown | stopped

/-- The existing owner serializes this state with the original watcher and
    continuous dispatcher. There is no intermediate open state. -/
structure Barrier (Program Observation : Type) where
  private mk ::
  binding : Binding
  initial : Program
  phase : Phase Program
  queued : List Observation

/-- Arm atomically with the existing registration before processing watcher
    observations or allowing foreground settlement to release any continuous
    work. This does not establish a registration or take any capture. -/
def arm (binding : Binding) (start : StartExpectation) (initial : CheckedProgram Program) :
    Option (Barrier Program Observation) :=
  if binding.matchesStart start && initial.binding == binding && initial.projection == start.projection then
    some ⟨binding, initial.executable, .held, []⟩
  else none

/-- Append only observations from the original watcher, without reordering the
    held prefix. After stop the registration no longer owns observations. -/
def retain (state : Barrier Program Observation) (registration : RegistrationReceipt)
    (observation : Observation) : Barrier Program Observation :=
  if registration != state.binding.registration then state else
  match state.phase with
  | .stopped => state
  | _ => { state with queued := state.queued ++ [observation] }

/-- Consume the startup decision once on the held registration. Missing or bad
    prerequisites at decision time refuse; absence of a decision leaves the caller
    in `held`, not in a retry loop. An unchanged decision opens this same
    barrier with no replacement program; a changed decision opens it with the
    one independently checked replacement. Neither starts new Loader work. -/
def settle (state : Barrier Program Observation) (request : AdoptionRequest)
    (signal : StartupSignal) (inputs : Inputs Program) : Option (Barrier Program Observation) := do
  let .held := state.phase | none
  if request.prepared.binding != state.binding then return { state with phase := .refused }
  match signal with
  | .refused => return { state with phase := .refused }
  | .unknownExchange => return { state with phase := .unknown }
  | .stopped => return { state with phase := .stopped }
  | .observing =>
    let some prepared := inputs.prepared | return { state with phase := .refused }
    let some program := checkedActivation state.binding inputs | return { state with phase := .refused }
    let publication := match program.activation with
      | .initial => state.binding.foreground.attempt ++ "/stage"
      | .changed _ publication _ => publication
    if prepared == request.prepared && prepared.activation == program.activation &&
        prepared.publication == publication && !prepared.structureAttempt.trimAscii.isEmpty &&
        !prepared.structureBasis.trimAscii.isEmpty then
      return { state with phase := .openWith program prepared false }
    else return { state with phase := .refused }

def observation (state : Barrier Program Observation) : AdoptionObservation :=
  match state.phase with
  | .held => .pending
  | .refused => .refused state.binding
  | .unknown => .unknown state.binding
  | .stopped => .stopped state.binding
  | .openWith _ prepared _ => .adopted ⟨prepared⟩

structure FirstBatch (Program Observation : Type) where
  binding : Binding
  program : Program
  predecessor : String
  observation : Observation

/-- The first post-foreground dispatch takes the head, on the same registration
    and active program. Its only predecessor is the original foreground generation.
    Later batching/settlement is the existing continuous loader's responsibility. -/
def takeFirst (state : Barrier Program Observation) :
    Option (FirstBatch Program Observation × Barrier Program Observation) := do
  let .openWith program prepared false := state.phase | none
  let head :: tail := state.queued | none
  let code := match program with
    | .initial => state.initial
    | .changed _ _ _ code => code
  let first := ⟨state.binding, code, state.binding.foreground.generation, head⟩
  return (first, { state with phase := .openWith program prepared true, queued := tail })

end Anechoic.Programmatic.SourceLoaderWire.StartupAdoption
