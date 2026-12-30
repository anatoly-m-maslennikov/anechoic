import Lean

namespace Anechoic.Programmatic.C211ProjectionHandoff

/-- Private wire messages for the split protocol have an explicit layout version.
    Both receivers reject the previous combined-layout message. -/
def wireVersion : Nat := 2

structure Scope where
  project : String
  runtime : String
  instanceId : String
  database : String
  deriving DecidableEq, Repr

structure StageRequest where
  version : Nat
  scope : Scope
  writer : String
  registration : String
  attempt : String
  batch : String
  predecessor : Option Nat
  generation : Nat
  transaction : String
  deriving DecidableEq, Repr

structure StageReceipt where
  issued : StageRequest
  nativeCommit : String
  deriving DecidableEq, Repr

inductive Settlement (receipt : Type) where
  | confirmed (value : receipt)
  | knownNoCommit
  | unknown
  deriving DecidableEq, Repr

/-- Produced by the authenticated C209 result or settlement lookup, never
    deserialized from the C211/C217 reply or supplied by a caller. -/
inductive NativeOutcome (request receipt : Type) where
  | committed (value : receipt)
  | aborted (issued : request)
  | unresolved
  deriving DecidableEq, Repr

/-- The owner obtains issuance independently of the batch body. C209 evidence
    proves a particular write committed or definitively did not commit. -/
def verifyStage (issued : StageRequest) (retained : Option StageReceipt)
    (native : NativeOutcome StageRequest StageReceipt) :
    Settlement StageReceipt → Settlement StageReceipt
  | .knownNoCommit =>
    if issued.version == wireVersion && native == .aborted issued && retained.isNone
    then .knownNoCommit else .unknown
  | .unknown => .unknown
  | .confirmed reply =>
    if issued.version == wireVersion && reply.issued == issued && !reply.nativeCommit.isEmpty &&
       native == .committed reply && retained == some reply then .confirmed reply
    else .unknown

/-- C201 supplies the admitted declaration separately from staged content.
    Resolve the identity from literal admitted declaration data, never from an
    event or a staged Project Declaration. The digest binds the exact basis. -/
structure DeclarationBasis where
  scope : Scope
  projectRoot : String
  declarationPath : String
  declarationDigest : String
  projectName : String
  modelDigest : String
  deriving DecidableEq, Repr

structure PublicationRequest where
  version : Nat
  basis : DeclarationBasis
  writer : String
  invocation : String
  expectedCursor : Option Nat
  target : Nat
  transaction : String
  deriving DecidableEq, Repr

structure PublicationReceipt where
  issued : PublicationRequest
  nativeCommit : String
  deriving DecidableEq, Repr

/-- The owner obtains `minted` only from the just-confirmed intent insertion,
    never from reading an existing intent after restart. Consuming this
    authority and beginning dispatch is serialized per publication basis. -/
def permitsDispatch (issued : PublicationRequest) (unresolved : List PublicationRequest)
    (minted : Option PublicationRequest) : Bool :=
  unresolved == [issued] && minted == some issued

inductive Phase where
  | startup
  | continuous
  deriving DecidableEq, Repr

inductive Refusal where
  | badBindingOrVersion
  | lostCursor
  | notRetained
  | wrongGeneration
  deriving DecidableEq, Repr

/-- Private startup keeps retained intervals available; ordinary loading does
    not prune them. C217 reads the issued generation from the same checked
    snapshot used by publication. A nonempty cursor cannot skip a generation. -/
def admitTarget (phase : Phase) (basis : DeclarationBasis) (cursor : Option Nat)
    (retained : List Nat) (startupCeiling : Option Nat) (request : PublicationRequest) :
    Except Refusal Nat := do
  if request.version != wireVersion || request.basis != basis then throw .badBindingOrVersion
  if request.expectedCursor != cursor then throw .lostCursor
  if !retained.contains request.target then throw .notRetained
  let next := (retained.filter (fun n => cursor.all (· < n))).mergeSort.head?
  match phase, cursor, startupCeiling with
  | .startup, none, some ceiling =>
    if request.target != ceiling then throw .wrongGeneration
  | .startup, some _, some ceiling =>
    if next != some request.target || request.target > ceiling then throw .wrongGeneration
  | .continuous, some _, none =>
    if next != some request.target then throw .wrongGeneration
  | _, _, _ => throw .wrongGeneration
  pure request.target

/-- C201 learns the startup ceiling only from an independently issued and
    corroborated STG write, not an unverified caller-supplied receipt. -/
def startupCeiling (issued : StageRequest) (retained : Option StageReceipt)
    (native : NativeOutcome StageRequest StageReceipt) (staged : Settlement StageReceipt) : Option Nat :=
  match verifyStage issued retained native staged with
  | .confirmed checked => some checked.issued.generation
  | _ => none

/-- C217 reads precisely the issued retained generation: valid_from is
    inclusive and valid_until is exclusive, even if a newer STG commit exists. -/
def visibleAt (target first : Nat) (last : Option Nat) : Bool :=
  first <= target && last.all (target < ·)

/-- Commit INT/MRT, verdicts and the issued transaction marker together.
    Do not require a post-commit native receipt inside its own transaction. -/
structure PublicationMarker where
  issued : PublicationRequest
  cursor : Nat
  deriving DecidableEq, Repr

def markerFor (request : PublicationRequest) : PublicationMarker :=
  ⟨request, request.target⟩

/-- Resolve an unknown outcome using the retained marker and C209's correlated
    native settlement. Missing evidence cannot establish abort or allow replay. -/
def recoverPublication (issued : PublicationRequest) (retained : Option PublicationMarker)
    (settled : Option PublicationReceipt) : Settlement PublicationReceipt :=
  match retained, settled with
  | some marker, some receipt =>
    if issued.version == wireVersion && receipt.issued == issued &&
       !receipt.nativeCommit.isEmpty && marker == markerFor issued then .confirmed receipt
    else .unknown
  | _, _ => .unknown

def mayMarkReady (stageIssued : StageRequest) (stageRetained : Option StageReceipt)
    (stageNative : NativeOutcome StageRequest StageReceipt) (stageReply : Settlement StageReceipt)
    (issued : PublicationRequest) (retained : Option PublicationMarker)
    (settled : Option PublicationReceipt) : Bool :=
  match verifyStage stageIssued stageRetained stageNative stageReply, recoverPublication issued retained settled with
  | .confirmed stg, .confirmed _ =>
    stg.issued.scope == issued.basis.scope && stg.issued.generation == issued.target
  | _, _ => false

private def scope : Scope := ⟨"project", "runtime", "instance", "db"⟩
private def stage : StageRequest := ⟨2, scope, "stg-writer", "watch", "attempt", "batch", some 3, 4, "stg-txn"⟩
private def stg : StageReceipt := ⟨stage, "stg-commit"⟩
private def basis : DeclarationBasis := ⟨scope, "/p", "/p/project.md", "decl-digest", "p", "model"⟩
private def publish : PublicationRequest := ⟨2, basis, "pub-writer", "invocation", some 3, 4, "pub-txn"⟩
private def receipt : PublicationReceipt := ⟨publish, "pub-commit"⟩
private def marker : PublicationMarker := markerFor publish

#guard verifyStage stage (some stg) (.committed stg) (.confirmed stg) == .confirmed stg
#guard verifyStage stage none (.committed stg) (.confirmed stg) == .unknown
#guard verifyStage stage (some stg) .unresolved (.confirmed stg) == .unknown
#guard verifyStage stage none (.aborted stage) .knownNoCommit == .knownNoCommit
#guard verifyStage stage none (.aborted { stage with transaction := "other" }) .knownNoCommit == .unknown
#guard startupCeiling stage (some stg) (.committed stg) (.confirmed stg) == some 4
#guard permitsDispatch publish [publish] (some publish)
#guard !permitsDispatch publish [publish] none
#guard !permitsDispatch publish [publish, { publish with invocation := "other" }] (some publish)
#guard (match admitTarget .startup basis (some 3) [5, 4, 3] (some 4) publish with
  | .ok 4 => true | _ => false)
#guard (match admitTarget .startup basis (some 2) [5, 4, 3] (some 4) { publish with expectedCursor := some 2 } with
  | .error .wrongGeneration => true | _ => false)
#guard (match admitTarget .continuous basis (some 3) [6, 4, 3, 5] none { publish with target := 5 } with
  | .error .wrongGeneration => true | _ => false)
#guard visibleAt 4 2 (some 5) && !visibleAt 5 2 (some 5)
#guard recoverPublication publish (some marker) (some receipt) == .confirmed receipt
#guard recoverPublication publish (some marker) none == .unknown
#guard recoverPublication publish (some { marker with cursor := 3 }) (some receipt) == .unknown
#guard recoverPublication { publish with transaction := "other" } (some marker) (some receipt) == .unknown
#guard mayMarkReady stage (some stg) (.committed stg) (.confirmed stg) publish (some marker) (some receipt)
#guard !mayMarkReady stage (some stg) (.committed stg) (.confirmed stg) publish none (some receipt)
#guard !mayMarkReady stage (some stg) .unresolved (.confirmed stg) publish (some marker) (some receipt)

end Anechoic.Programmatic.C211ProjectionHandoff
