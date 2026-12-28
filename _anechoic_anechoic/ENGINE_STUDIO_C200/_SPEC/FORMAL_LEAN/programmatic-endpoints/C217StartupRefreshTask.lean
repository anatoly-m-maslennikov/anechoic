import DbAdapter
import DraftC217StartupRefreshCompletion
import project.anechoic_solution

/-! Private startup task surface, not an IPC endpoint, public tool, or proof
    of an installed task host. A separate CLI host invokes the declared C217
    in-process unit on a single admitted startup and exits; it has no DB grant,
    resident IPC or HTTP listener. Ordinary C217 lowering and EP28 are separate. -/
namespace Anechoic.C217.StartupRefreshTask

open Lean (Json)
open FormalSpec Anechoic.LocalDatabase Anechoic.Programmatic
open Anechoic.Programmatic.Endpoint (InternalBatchCapability)
open Anechoic.Model.Stage1RetainedRefresh (Selection)
open Anechoic.C217.Stage1RetainedPublication

def operation : String := "refresh_startup_projection"

/-- These predicates are part of the ordered RW transaction. There is no
    separate C209 RO request, connection, or capability for this task. -/
def inputTables : List String := ["anechoic_loader.stg_ops_load_attempts", "anechoic_loader.stg_atoms",
  "canon.ops_model_attempts", "canon.mrt_model", "canon.mrt_resolved_templates"]

def access : Api.Access where
  imports := [.db_adapter .rw]
  db.rw := ["atom_processor.int_parsed_atoms", "atom_processor.int_parsed_atom_relations",
    "atom_processor.ops_parse_atom_issues", "atom_processor.mrt_atoms", "atom_processor.ops_startup_reprojection"]
  db.definitions := [.table "atom_processor.mrt_atoms", .view "atom_processor.mrt_current_hashes"]

inductive Phase where
  | freshStarting | other
  deriving DecidableEq

structure Request where
  foreground : Selection
  projectPath : String
  modelAttempt : String
  watcher : String
  job : String
  effectiveArtifact : String
  refreshProgram : String
  deriving DecidableEq

/-- Independent evidence of the original C211 registration held closed to
    continuous dispatch. This does not give C217 a Loader handle or a call. -/
structure HeldIntake where
  scope : RuntimeScope
  startup : String
  attempt : String
  generation : String
  watcher : String
  deriving DecidableEq

/-- Private launcher issuance, never input from the task requester. The path
    is the actual selected database; the marker's database label is not it. -/
structure Issuance where
  launcher : Component
  phase : Phase
  expected : Request
  databasePath : DatabasePath
  held : Option HeldIntake

/-- Independently issued C217 batch authority and exact native opening on
    C209; SQL payload and readback cannot supply or replace this witness. -/
structure Authority where
  openingCall : DatabaseCall
  opening : DatabaseOpening
  writer : Connection .rw
  batch : InternalBatchCapability

/-- Independent package verifier output, not task wire data. `checkedSteps`
    binds the ordered refresh SQL and parameters to `request.refreshProgram`;
    `request.effectiveArtifact` is the distinct checked C211 program pin. -/
structure VerifiedProgram where
  request : Request
  inputs : CheckedRefresh
  checkedSteps : List SqlStatement

structure Receipt where
  private mk ::
  request : Request
  native : CommitReceipt

inductive Failure where
  | notDispatched | alreadySpent | aborted | unknown
  | committedWithoutExactResult (native : CommitReceipt)

abbrev Reply := Except Failure Receipt

/-- Application signature only: no transport or endpoint inventory entry. The
    separate task lifetime is short-lived, not the component's resident role. -/
def contract : Api.ApcContract access where
  caller := .only [.component "Engine Runtime"]
  input := .call operation Request
  output := Reply
  typed_errors := {
    Cause := Failure
    mapping := { encode := .error, decode := fun r => match r with
      | .error cause => some cause | .ok _ => none, preserves_cause := fun _ => rfl }
    witness := .notDispatched }
  side_effects := .from_access (.db .rw)
  schema_effects := access.db.definitions

/-- Host description only, not Component execution or a launcher binding.
    The hosting CLI delegates to C217's in-process `run` unit. Only the unit,
    not the host, receives the scoped authority; the host exposes no listener. -/
structure HostBoundary where
  lifetime : ProcessLifetime
  unitOwner : Component
  hostAccess : Api.Access

def taskHost : HostBoundary := ⟨.short_lived, .atomProjection, {}⟩

def publicationId (request : Request) : String := request.job ++ "/atoms"

/-- The launch owner keeps this slot per original startup, including across a
    transport failure. Consuming it does not grant another launch or Ready. -/
inductive State where
  | unspent | spent
  deriving DecidableEq

def authorityScope (request : Request) : AccessScope :=
  let s := request.foreground
  ⟨s.scope.project, s.scope.runtime, s.scope.instanceId, .atomProjection, s.database, operation⟩

private def admits (issued : Issuance) (authority : Authority) (request : Request) : Bool :=
  let s := request.foreground
  let scope := authorityScope request
  let db : DatabaseTarget := ⟨s.database, s.storage⟩
  let call := authority.openingCall
  issued.launcher == .engineRuntime && issued.phase == .freshStarting && issued.expected == request &&
    !request.watcher.trimAscii.isEmpty &&
    issued.held == some ⟨s.scope, s.startup, s.attempt, s.generation, request.watcher⟩ &&
    call == ⟨request.job ++ "/open-write", db, ⟨scope, .dbAdapter, .dbWrite⟩, .openConnection .rw⟩ &&
    verifiesOpening call authority.opening && authority.opening.connection.handle == authority.writer.connection_id &&
    authority.writer.matches issued.databasePath s.server &&
    authority.batch == ⟨.atomProjection, scope, db, operation⟩

/-- Check the issued C213 settlement on the very same database transaction
    as the marker/STG and layout checks. A bare committed row, a later attempt,
    or a digest not tied to the original foreground is insufficient. -/
def guardModelOutcome (request : Request) : SqlStatement :=
  let s := request.foreground
  ⟨"SELECT CASE WHEN count(*)=1 THEN true ELSE error('C217 startup Model outcome does not match') END " ++
    "FROM canon.ops_model_attempts WHERE processor='model' AND status='committed' " ++
    "AND instance_id=? AND attempt_id=? AND result_model_sha256=? AND result_artifact_sha256=? " ++
    "AND json_extract_string(input_basis,'$.foreground_attempt')=? AND json_extract_string(input_basis,'$.generation')=? " ++
    "AND json_extract_string(input_basis,'$.canonical_model')=? AND json_extract_string(input_basis,'$.canonical_artifact')=?",
    [s.scope.instanceId, request.modelAttempt, s.effectiveModel, request.effectiveArtifact,
      s.attempt, s.generation, s.canonicalModel, s.canonicalArtifact].map Json.str⟩

private def prepare (issued : Issuance) (authority : Authority) (verified : VerifiedProgram)
    (request : Request) : Except String TransactionRequest := do
  unless admits issued authority request && verified.request == request &&
      verified.inputs.projectPath == request.projectPath && (⟨request.projectPath⟩ : DatabasePath).valid &&
      !request.modelAttempt.trimAscii.isEmpty && isDigest request.refreshProgram do
    throw "Startup task evidence does not match"
  let steps ← publishStartupRefresh request.foreground request.job request.effectiveArtifact verified.inputs
  let first := guardModelOutcome request
  let same := fun (l r : SqlStatement) => l.sql == r.sql && l.parameters == r.parameters
  unless steps.length + 1 <= 25 && (first :: steps).length == verified.checkedSteps.length &&
      ((first :: steps).zip verified.checkedSteps).all (fun (a,b) => same a b) do
    throw "Startup task batch does not match the verified program"
  return ⟨authority.writer, publicationId request, first, steps⟩

/-- An invalid result does not erase an independently confirmed native commit. -/
private def settle (issued : Request) (tx : TransactionRequest) (seen : TransactionObservation) : Reply :=
  match classify_transaction tx seen with
  | some (.ok committed) =>
    if committed.commit_id.trimAscii.isEmpty then .error .unknown else
    match classify_transaction_result tx seen with
    | some (.ok result) =>
      if result.results.getLast?.join.any (fun rows => rows.columns.map (·.name) == completionColumns &&
          rows.rows == [completionRow issued.foreground issued.job issued.effectiveArtifact]) then
        .ok ⟨issued, committed⟩
      else .error (.committedWithoutExactResult committed)
    | _ => .error (.committedWithoutExactResult committed)
  | some (.error _) => match seen with
    | .aborted .. => .error .aborted
    | _ => .error .unknown
  | none => .error .unknown

/-- Dispatch once or not at all. The owner must retain the consumed slot; no
    path recaptures STG, installs a program in C211, retries, or asserts Ready. -/
def run (issued : Issuance) (state : State) (authority : Authority) (verified : VerifiedProgram)
    (submit : TransactionRequest → TransactionObservation) (request : Request) : State × Reply :=
  match state with
  | .spent => (.spent, .error .alreadySpent)
  | .unspent =>
    match prepare issued authority verified request with
    | .error _ => (.spent, .error .notDispatched)
    | .ok tx => (.spent, settle request tx (submit tx))

end Anechoic.C217.StartupRefreshTask
