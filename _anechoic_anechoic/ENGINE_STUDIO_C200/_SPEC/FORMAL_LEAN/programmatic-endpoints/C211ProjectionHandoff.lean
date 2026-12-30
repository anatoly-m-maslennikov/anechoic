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

/-- The retained evidence comes from the issued writer's authoritative state.
    Missing, uncorrelated, or unconfirmed evidence after dispatch is unknown. -/
def verifyStage (issued : StageRequest) (retained : Option StageReceipt) :
    Settlement StageReceipt → Settlement StageReceipt
  | .knownNoCommit => .knownNoCommit
  | .unknown => .unknown
  | .confirmed reply =>
    if issued.version == wireVersion && reply.issued == issued &&
       !reply.nativeCommit.isEmpty && retained == some reply then .confirmed reply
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

/-- `retained` enumerates the committed generations for the admitted DB.
    `cursor` is C217's durable publication marker, not C211's checkpoint. -/
def admitTarget (phase : Phase) (basis : DeclarationBasis) (cursor : Option Nat)
    (retained : List Nat) (staged : StageReceipt) (request : PublicationRequest) :
    Except Refusal Nat := do
  if request.version != wireVersion || request.basis != basis || staged.issued.scope != basis.scope then
    throw .badBindingOrVersion
  if request.expectedCursor != cursor then throw .lostCursor
  if !retained.contains request.target then throw .notRetained
  let required := match phase with
    | .startup => some staged.issued.generation
    | .continuous => (retained.filter (fun n => cursor.all (· < n))).mergeSort.head?
  if required != some request.target then throw .wrongGeneration
  if !cursor.all (· < request.target) then throw .wrongGeneration
  pure request.target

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

def mayMarkReady (stage : Settlement StageReceipt) (issued : PublicationRequest)
    (retained : Option PublicationMarker) (settled : Option PublicationReceipt) : Bool :=
  match stage, recoverPublication issued retained settled with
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

#guard verifyStage stage (some stg) (.confirmed stg) == .confirmed stg
#guard verifyStage stage none (.confirmed stg) == .unknown
#guard verifyStage stage (some stg) (.confirmed { stg with issued := { stage with batch := "other" } }) == .unknown
#guard (match admitTarget .startup basis (some 3) [5, 4, 3] stg publish with
  | .ok 4 => true | _ => false)
#guard (match admitTarget .startup basis (some 3) [5, 4, 3] stg { publish with target := 5 } with
  | .error .wrongGeneration => true | _ => false)
#guard (match admitTarget .continuous basis (some 3) [6, 4, 3, 5] stg { publish with target := 5 } with
  | .error .wrongGeneration => true | _ => false)
#guard visibleAt 4 2 (some 5) && !visibleAt 5 2 (some 5)
#guard recoverPublication publish (some marker) (some receipt) == .confirmed receipt
#guard recoverPublication publish (some marker) none == .unknown
#guard recoverPublication publish (some { marker with cursor := 3 }) (some receipt) == .unknown
#guard recoverPublication { publish with transaction := "other" } (some marker) (some receipt) == .unknown
#guard mayMarkReady (.confirmed stg) publish (some marker) (some receipt)
#guard !mayMarkReady (.confirmed stg) publish none (some receipt)
#guard !mayMarkReady .unknown publish (some marker) (some receipt)

end Anechoic.Programmatic.C211ProjectionHandoff
