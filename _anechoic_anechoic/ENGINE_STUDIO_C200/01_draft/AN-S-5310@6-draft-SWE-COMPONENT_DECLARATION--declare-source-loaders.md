---
atom_family: SPEC
atom_id: AN-S-5310
container:
  component: C200
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: draft
  version: 6
  updated_at: '2026-12-26T00:26:54Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5310@5
---

## Summary

Declare Source Loaders

## Purpose

Keep staging current with changes to admitted Project source files. Reuse
C203's internal EP38 `start_loaders` and EP39 `stop_loaders` for C201 to
coordinate registration and removal by the admitted ANECHOIC Project folder.
Resolve the folder only within the call's admitted Project/Runtime/instance;
never infer a Project from an unbound path or observe another Project. Start
registers the folder and triggers initial load inside C211. C203 owns coordination and the EP38/39
wire declarations, not observation, watcher state, staging writes, or the
C211 process. Neither call starts or stops the shared watcher or process.

EP38 succeeds only after C211 confirms the exact registration and the first
atomic staging and projection transaction settles on the issued C211 writer.
Return the Model and checked SQL artifact identity with that one confirmed
commit. C201 compares them to the independently admitted C217 basis. No
second commit or separate projection job is implied by the staging reply. Match the admitted
Project/Runtime/instance, Project selection and Manifest, the ordered roots
and exact Project Declaration file when admitted, database/storage,
server, shared watcher, attempt, and exact foreground batch and generation.
The Project binding is correlation evidence, not a grant or a source of new
roots. The first generation is selected in admitted startup work, not
inferred from the reply. C211 alone establishes the admitted registration before capture. No
observation, batch, or receipt from another Project can satisfy this call.
The caller must use its already-admitted selection and writer, not authority
asserted by the reply. A missing, uncorrelated or uncertain response is not
success. Preserve terminal errors and only confirmed effects, including
when the failure-marker write is uncertain. Do not retry, replay, or undo
an already confirmed effect. Return the confirmed C211 registration
independently of the first-stage outcome. If staging fails, keep the Project
Not Ready; C201 may retain the matching registration for a later explicit
removal. Never infer registration or removal from a database commit, missing
reply, or unmatched registration evidence.

EP39 succeeds only on C211's correlated confirmation that the matching
registration was removed, observation for that Project ceased, and its
loader work settled. Match both the original registration attempt and this
stop invocation; a stop acknowledgement alone or a lost reply is not
settlement. No other Project's registration or Ready is affected.

The EP38/39 wire records below are formal declarations owned by C203. C201
and C211 may elaborate that declaration; neither imports the other's or
C203's runtime implementation to use it. The shared Runtime, loader batch,
and database receipt vocabulary is not C211 implementation. The declared
wire records do not alias, embed, or re-export C211's `LoadRequest` or
`StagingCommit`.

`load_anechoic` (EP23) is an owner-local operation invoked by the watcher
inside C211. C203 never invokes EP23 and receives no carrier payload or
live file-event feed. EP38 returns only scoped foreground settlement evidence.
C201 launches the one resident C211 process by its CLI entry point. C201
passes its admitted Project roster through an inherited input pipe. C211
opens each writer through C209 under the supplied issued grant, binds the
one listener at `ANECHOIC_C211_SOCKET`, and confirms the matched Project and
writer roster with one startup receipt on the inherited output pipe. C201
checks the receipt against its admitted roster before calling EP38. The
pipes close after that exchange. A missing or mismatched startup receipt is
an error, not a retry or Project Ready. C211 listens on that one local Unix
socket for EP38/39 using JSON Lines: each call
sends one request record and receives one terminal reply record. Neither
registration nor staging runs as a separate CLI command. The folder is the
only endpoint argument; the invocation envelope carries the already-admitted
Project and correlation context. The JSON request has `method`, `folder`,
and `context`; `context` is the corresponding start expectation or removal
evidence, with the Project binding and scope represented as records. C211
checks it against the binding issued for that Project, not against authority
asserted by the request or reply. The start reply separates `registration`
from `staging`; the stop reply contains `removal` or an explicit `error`.
Only project correlation and observed settlement cross this wire. No C209
credentials, loader object, carrier payload, file event feed or EP23 call is
exposed on this socket.

## Formal Identity

```lean
import StudioComponentIdentity
import project.anechoic_structure

open Anechoic.Programmatic
open Anechoic.Programmatic.Endpoint (EndpointIdentity)

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C203"
  parent := "C200"
  name := "Source Loaders"
  ordered := true
  layer := some 2
  viewpoint_whitelist := ["SWE"]
  order_number := some 3
  execution := some "In-Process"

def direct_endpoints : List (String × EndpointIdentity) :=
  [("EP38", ⟨.sourceLoaders, "start_loaders", some .runtime_start_stop⟩),
   ("EP39", ⟨.sourceLoaders, "stop_loaders", some .runtime_start_stop⟩)]
```

## Formal Access

```lean
import RuntimeEndpoint
import LoaderContracts

namespace Anechoic.Programmatic.SourceLoaderWire

def access : FormalSpec.Api.Access := {}

end Anechoic.Programmatic.SourceLoaderWire
```

## Formal Contract

```lean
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

abbrev StopReply := RuntimeEndpoint.Reply RemovalReceipt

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

def start_loaders : RuntimeEndpoint.Contract access where
  binding := loader_ipc
  call_scope := .project_runtime_instance
  caller := .only [.component "Engine Runtime"]
  input := .call "start_loaders" String
  output := StartReply
  typed_errors := StartReply.typed_errors
  side_effects := .none
  owner_effect := .start_source_loaders

def stop_loaders : RuntimeEndpoint.Contract access where
  binding := loader_ipc
  call_scope := .project_runtime_instance
  caller := .only [.component "Engine Runtime"]
  input := .call "stop_loaders" String
  output := StopReply
  typed_errors := RuntimeEndpoint.typed_errors RemovalReceipt
  side_effects := .none
  owner_effect := .stop_source_loaders

#guard start_loaders.toIpcContract.valid && stop_loaders.toIpcContract.valid &&
  decide (start_loaders.binding.transport = .unix_domain_socket) &&
  stop_loaders.binding.address_setting == "ANECHOIC_C211_SOCKET" &&
  stop_loaders.binding.message_protocol == "json-lines"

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
```
