import RuntimeEndpoint
import LoaderContracts

namespace Anechoic.Programmatic.SourceLoaderWire

open FormalSpec FormalSpec.Api Endpoint
open Anechoic.Foreground (PipelineReply)
open Anechoic.LocalDatabase (Connection DatabasePath CommitReceipt)

structure ProjectBinding where
  scope : RuntimeScope
  anechoic_folder : String
  manifest : String
  database : DatabasePath
  storage_id : String
  server_instance : String
  watcher_id : String
  anechoic_roots : List String
  project_declaration : Option String
  deriving DecidableEq

def ProjectBinding.coverage (binding : ProjectBinding) : List String :=
  binding.anechoic_roots ++ binding.project_declaration.toList

def ProjectBinding.coversPath (binding : ProjectBinding) (path : String) : Bool :=
  withinRoots binding.anechoic_roots path || binding.project_declaration == some path

def ProjectBinding.coversBatch (binding : ProjectBinding) (paths : List String)
    (effects : List ChangeEffect) : Bool :=
  paths == binding.coverage && (effects.flatMap ChangeEffect.paths).all binding.coversPath

structure ProjectionIdentity where
  model : String
  artifact : String
  deriving DecidableEq

/-- Trusted correlation context, not EP38 input. -/
structure StartExpectation where
  project : ProjectBinding
  attempt_id : String
  foreground_generation : String
  projection : ProjectionIdentity

structure RegistrationReceipt where
  project : ProjectBinding
  attempt_id : String
  deriving DecidableEq

structure StartReceipt where
  batch : LoaderBatch
  committed : LoaderCommit
  projection : ProjectionIdentity
  database_commit : CommitReceipt

structure RemovalEvidence where
  project : ProjectBinding
  registered_by : String
  invocation_id : String
  deriving DecidableEq

/-- Successful removal means no observation registration or unsettled loader work
    remains for this exact Project binding and registration attempt. -/
structure RemovalReceipt where
  removed : RemovalEvidence

structure StartReply where
  registration : Option RegistrationReceipt
  staging : PipelineReply StartReceipt

structure StopRequest where
  folder : String
  context : RemovalEvidence

abbrev StopReply := RuntimeEndpoint.Reply RemovalReceipt

def removalInvocationValid (request : RemovalEvidence) : Bool :=
  let invocation := request.invocation_id
  !invocation.isEmpty && invocation.trimAscii.toString == invocation &&
    !invocation.toList.any (fun c => c == '/' || c == '\\' || c == '\x00') &&
    invocation != request.registered_by

def StartReply.typed_errors : TypedErrorOutput StartReply :=
  let stage := PipelineReply.typed_errors StartReceipt
  { Cause := Option RegistrationReceipt × stage.Cause
    mapping := {
      encode := fun (registration, cause) => ⟨registration, stage.mapping.encode cause⟩
      decode := fun reply => (stage.mapping.decode reply.staging).map (reply.registration, ·)
      preserves_cause := by
        rintro ⟨registration, cause⟩
        change (stage.mapping.decode (stage.mapping.encode cause)).map (registration, ·) = _
        rw [stage.mapping.preserves_cause]
        rfl }
    witness := (none, stage.witness) }

def loader_ipc : IpcBinding :=
  ⟨.unix_domain_socket, "ANECHOIC_C211_SOCKET", "json-lines"⟩

def StartExpectation.matches (expected : StartExpectation) (admitted : ProjectBinding) : Bool :=
  expected.project == admitted && admitted.anechoic_folder.startsWith "/" &&
    !admitted.watcher_id.trimAscii.isEmpty && !admitted.anechoic_roots.isEmpty &&
    !expected.attempt_id.trimAscii.isEmpty && !expected.foreground_generation.trimAscii.isEmpty &&
    !expected.projection.model.trimAscii.isEmpty && !expected.projection.artifact.trimAscii.isEmpty

def RemovalEvidence.matches (request : RemovalEvidence) (admitted : ProjectBinding) (registration : String) : Bool :=
  request.project == admitted && request.registered_by == registration &&
    !registration.trimAscii.isEmpty && !request.invocation_id.trimAscii.isEmpty

def confirmed_registration (folder : String) (request : StartExpectation)
    (admitted : ProjectBinding) (reply : StartReply) : Option RegistrationReceipt := do
  let registered ← reply.registration
  if folder == admitted.anechoic_folder && request.matches admitted &&
      registered.project == admitted && registered.attempt_id == request.attempt_id then
    some registered
  else none

def accept_start_receipt (folder : String) (request : StartExpectation) (admitted : ProjectBinding)
    (issued_writer : Connection .rw) (reply : StartReply) : Option StartReceipt := do
  let _ ← confirmed_registration folder request admitted reply
  let receipt ← reply.staging.result.toOption
  let batch := receipt.batch
  let tx := receipt.database_commit
  if batch.scope != admitted.scope || batch.watcher != admitted.watcher_id ||
      batch.generation != request.foreground_generation || batch.phase != .foreground ||
      batch.previousGeneration.isSome || batch.basis.isSome || receipt.projection != request.projection ||
      !admitted.coversBatch batch.coveredPaths batch.observedEffects ||
      receipt.committed.receipt.loader != .anechoic || !matchesLoaderBatch batch receipt.committed.receipt ||
      receipt.committed.receipt.effects != batch.observedEffects ||
      tx.connection != issued_writer || !issued_writer.matches admitted.database admitted.server_instance ||
      tx.transaction_id != request.attempt_id ++ "/stage" || tx.commit_id.isEmpty then none
  else
    let [_] := reply.staging.confirmed_effects.filter (fun effect =>
      effect.connection == tx.connection && effect.transaction_id == tx.transaction_id &&
      effect.commit_id == tx.commit_id) | none
    some receipt

def accepts_removal (folder : String) (request : RemovalEvidence) (admitted : ProjectBinding) (registration : String)
    (reply : StopReply) : Bool :=
  folder == admitted.anechoic_folder && request.matches admitted registration &&
    reply.toOption.any (fun receipt => receipt.removed == request)

example (folder : String) (request : RemovalEvidence) (admitted : ProjectBinding) (registration : String)
    (error : CallError RuntimeEndpoint.Fault) :
    accepts_removal folder request admitted registration (.error error) = false := by simp [accepts_removal, Except.toOption]

example :
    let admitted : ProjectBinding :=
      ⟨⟨"A", "runtime", "instance"⟩, "/a/.anechoic", "manifest",
        ⟨"/a/data.db"⟩, "storage", "server", "studio-watcher", ["/a/.anechoic"], some "/a/project.md"⟩
    let request : RemovalEvidence := ⟨admitted, "start-1", "stop-1"⟩
    let foreign := { admitted with scope := { admitted.scope with instanceId := "foreign" } }
    let accepts := accepts_removal admitted.anechoic_folder request admitted "start-1"
    let start : StartExpectation := ⟨admitted, "start-1", "generation-1", ⟨"model", "sql-artifact"⟩⟩
    let registration : RegistrationReceipt := ⟨admitted, "start-1"⟩
    let failed := PipelineReply.failure (Value := StartReceipt) (.invalid_input "First stage refused")
    let retained := confirmed_registration admitted.anechoic_folder start admitted
    retained ⟨some registration, failed⟩ = some registration ∧
    retained ⟨none, failed⟩ = none ∧
    retained ⟨some { registration with project := foreign }, failed⟩ = none ∧
    retained ⟨some { registration with attempt_id := "start-0" }, failed⟩ = none ∧
    admitted.coversBatch ["/a/.anechoic", "/a/project.md"] [.created "/a/project.md"] = true ∧
    admitted.coversBatch ["/a/.anechoic"] [] = false ∧
    admitted.coversBatch ["/a/.anechoic", "/a/project.md"] [.created "/a/other.md"] = false ∧
    admitted.coversBatch ["/a/.anechoic", "/a/project.md"] [.created "/a/project.md/child"] = false ∧
    accepts (.ok ⟨request⟩) = true ∧
    accepts_removal "/b/.anechoic" request admitted "start-1" (.ok ⟨request⟩) = false ∧
    accepts (.ok ⟨{ request with project := foreign }⟩) = false ∧
    accepts (.ok ⟨{ request with registered_by := "start-0" }⟩) = false ∧
    accepts (.ok ⟨{ request with invocation_id := "stop-0" }⟩) = false := by
  native_decide

end Anechoic.Programmatic.SourceLoaderWire
