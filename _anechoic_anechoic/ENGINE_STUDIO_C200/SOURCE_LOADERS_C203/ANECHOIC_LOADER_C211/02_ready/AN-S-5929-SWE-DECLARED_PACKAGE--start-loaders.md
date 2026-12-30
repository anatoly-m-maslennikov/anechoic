---
atom_family: SPEC
atom_id: AN-S-5929
container:
  component: C211
tier: 2
context:
  template: declared_package
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5929@2
  - AN-S-5929@3
state:
  status: ready
  version: 4
  updated_at: '2026-12-30T16:01:48+00:00'
---
## Summary

start_loaders

## Purpose

Register Runtime's exact project, ANECHOIC folder, prefix and DB binding.
Watch only the supplied ANECHOIC folder. Select regular files by basename
prefix and `.md` suffix. No template or Project Declaration exception.

The watcher buffers events before inventory and owns all file reads.
Cold start reads all candidates. Warm start and detected loss, overflow,
restart or root replacement share one reconciliation against the committed
checkpoint. Reuse hashes on trusted unchanged file versions; read only
new, changed or uncertain files. Submit ordered captured bytes, removals
and unavailable paths to EP23, without mixing Projects. If a create/change
loses its file before capture, submit a vanished-file observation. Explicit
removal stays a removal; a read or enumeration error carries its affected
file or subtree and typed reason. Do not abort unrelated captures. A later
appearance is a fresh observation, not a replay of the failed read. If the
capture is known superseded or the inventory invalidated before dispatch,
discard it without any retirement and reconcile from disk.

Hash file bytes with SHA-256. Hash a folder from the sorted direct child
names, kinds and hashes, using folder hashes for subfolders. Advance the
checkpoint only on the matching STG commit. Full body rereads are fallback:
target fewer than 5% of warm starts, excluding cold or explicitly requested
full reads. Periodic reconciliation is deferred (`AN-T-4535`).

Return registration and STG settlement only. A confirmed commit with path
issues advances that Project and keeps draining. Only a matching receipt from the issued work and authoritative retained
state moves the cursor. A proven continuous transaction abort preserves the
checkpoint and coalesces one fresh reconciliation on current disk. Do not
replay the batch or spin on an unchanged fault. A permanent refusal stops
that registration with a typed reason; a failed foreground load fails
startup and preserves a confirmed registration for EP39. An unknown commit pauses only that Project until
authoritative settlement; keep any known registration for EP39. No C217 call
or wait for INT or MRT.

Emit registration, reconciliation start/end and drain resumption to stdout.
Emit event loss, typed capture failures and any pause to stderr. Include
Project, registration, attempt, phase and reason; include the admitted path
when known. Log neither carrier bytes nor credentials.

## Formal Identity

```lean
import C211
import C211ProjectionHandoff
import C211PathCheckpoint

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def endpoint_identity : EndpointIdentity := ⟨.anechoicLoader, "start_loaders", some .runtime_start_stop⟩
def endpoint_id : String := "EP38"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := {}
```

## Formal Contract

```lean
open FormalSpec FormalSpec.Api

namespace C211WatchRegistration

open Anechoic.Programmatic.C211ProjectionHandoff

structure Request where
  version : Nat
  scope : Scope
  projectFolder : String
  anechoicFolder : String
  prefixText : String
  attemptId : String

inductive Staging where
  | retained (commit : StageReceipt)
  | refused (code : String)
  | unknown

structure Reply where
  registrationId : Option String
  staging : Staging

def settle (issued : StageRequest) (retained : Option StageReceipt)
    (native : NativeOutcome StageRequest StageReceipt) (reply : Reply) : Reply :=
  if reply.registrationId != some issued.registration then ⟨none, .unknown⟩
  else
    let reported := match reply.staging with
      | .retained receipt => .confirmed receipt
      | .refused _ => .knownNoCommit
      | .unknown => .unknown
    match verifyStage issued retained native reported with
    | .confirmed checked => ⟨reply.registrationId, .retained checked⟩
    | .knownNoCommit => reply
    | .unknown => ⟨reply.registrationId, .unknown⟩

def mayDrain (issued : StageRequest) (retained : Option StageReceipt)
    (native : NativeOutcome StageRequest StageReceipt) (reply : Reply) : Bool :=
  match (settle issued retained native reply).staging with
  | .retained _ => true
  | _ => false

private def issued : StageRequest :=
  ⟨wireVersion, ⟨"p", "r", "i", "db"⟩, "writer", "watch-A", "attempt-A", "batch-A", none, 1, "txn-A"⟩
private def retained : StageReceipt := ⟨issued, "commit-A"⟩

#guard mayDrain issued (some retained) (.committed retained) ⟨some "watch-A", .retained retained⟩
#guard !mayDrain issued (some retained) .unresolved ⟨some "watch-A", .retained retained⟩
#guard !mayDrain issued (some retained) (.committed retained) ⟨some "watch-B", .retained retained⟩

inductive Continuation where
  | drain (generation : Nat)
  | reconcile (checkpoint : Option Nat)
  | stopped (checkpoint : Option Nat)
  | awaitSettlement (checkpoint : Option Nat)
  deriving DecidableEq

inductive ContinuousOutcome where
  | confirmedMatching (commit : StageReceipt)
  | supersededBeforeDispatch
  | confirmedAbort
  | permanentRefusal
  | unknown

def continuousNext (checkpoint : Option Nat) : ContinuousOutcome → Continuation
  | .confirmedMatching commit => .drain commit.issued.generation
  | .supersededBeforeDispatch | .confirmedAbort => .reconcile checkpoint
  | .permanentRefusal => .stopped checkpoint
  | .unknown => .awaitSettlement checkpoint

#guard continuousNext none (.confirmedMatching retained) == .drain 1
#guard continuousNext (some 4) .supersededBeforeDispatch == .reconcile (some 4)
#guard continuousNext (some 4) .confirmedAbort == .reconcile (some 4)
#guard continuousNext (some 4) .permanentRefusal == .stopped (some 4)
#guard continuousNext (some 4) .unknown == .awaitSettlement (some 4)

inductive LogEvent where
  | registered | reconcileStarted | reconcileFinished | resumed
  | eventLoss | captureFailed | paused
  deriving DecidableEq

def toStderr : LogEvent → Bool
  | .eventLoss | .captureFailed | .paused => true
  | _ => false

#guard toStderr .captureFailed && toStderr .paused && !toStderr .resumed

end C211WatchRegistration

namespace C211Checkpoint

structure Child where
  name : String
  kind : String
  digest : String

def folderHashInput (children : List Child) : ByteArray :=
  let ordered := children.mergeSort (fun a b => compare a.name b.name != .gt)
  let rows := ordered.map fun x =>
    Lean.Json.arr #[.str x.name, .str x.kind, .str x.digest]
  ("anechoic-c211-folder-v1\n" ++ (Lean.Json.arr rows.toArray).compress).toUTF8

def canReuse := Anechoic.Programmatic.C211PathCheckpoint.canReuse

end C211Checkpoint

def start_loaders : RuntimeEndpoint.Contract access where
  binding := loader_ipc
  call_scope := .project_runtime_instance
  caller := .only [.component "Engine Runtime"]
  input := .call "start_loaders" C211WatchRegistration.Request
  output := RuntimeEndpoint.Reply C211WatchRegistration.Reply
  typed_errors := RuntimeEndpoint.typed_errors C211WatchRegistration.Reply
  side_effects := .none
  owner_effect := .start_source_loaders
```

## Formal Solution

Reject overlapping Project roots before registering. Read the authenticated
issuance prepared before dispatch, not an issuance echoed by the loader.
Verify its receipt against authoritative retained state before draining.
Reject the old combined-wire layout before dispatch.

```lean
open C211WatchRegistration
open Anechoic.Programmatic.C211ProjectionHandoff (StageRequest StageReceipt NativeOutcome wireVersion)

@[endpoint]
def start_loaders
    (readIssued : C211WatchRegistration.Request → IO (Option StageRequest))
    (registerAndSettle : StageRequest → C211WatchRegistration.Request →
      IO (RuntimeEndpoint.Reply C211WatchRegistration.Reply))
    (readRetained : StageRequest → IO (Option StageReceipt))
    (readNative : StageRequest → IO (NativeOutcome StageRequest StageReceipt))
    (request : C211WatchRegistration.Request) : IO (RuntimeEndpoint.Reply C211WatchRegistration.Reply) := do
  if request.version != wireVersion then
    return .error (.invalid_input "Unsupported staging wire version")
  match ← readIssued request with
  | none => pure (.error (.invalid_input "Missing trusted staging issuance"))
  | some issued =>
    if issued.version != request.version || issued.scope != request.scope || issued.attempt != request.attemptId then
      pure (.error (.invalid_input "Mismatched trusted staging issuance"))
    else
      match ← registerAndSettle issued request with
      | .error err => pure (.error err)
      | .ok reply => pure (.ok (settle issued (← readRetained issued) (← readNative issued) reply))
```
