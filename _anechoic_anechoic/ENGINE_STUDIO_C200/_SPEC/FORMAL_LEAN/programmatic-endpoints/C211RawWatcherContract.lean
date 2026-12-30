import C211ProjectionHandoff
import C211PathCheckpoint

namespace C211WatchRegistration

open Anechoic.Programmatic.C211ProjectionHandoff

structure Request where
  version : Nat
  scope : Anechoic.Programmatic.C211ProjectionHandoff.Scope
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
