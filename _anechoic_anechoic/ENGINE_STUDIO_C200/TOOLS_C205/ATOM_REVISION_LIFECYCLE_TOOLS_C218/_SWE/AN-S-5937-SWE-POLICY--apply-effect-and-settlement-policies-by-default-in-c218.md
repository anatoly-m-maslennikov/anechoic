---
atom_family: SPEC
atom_id: AN-S-5937
container:
  component: C218
tier: 2
context:
  template: policy
  viewpoint: SWE
state:
  status: active
  version: 1
  updated_at: '2026-12-30T09:49:13+00:00'
---
## Summary

Apply effect and settlement policies by default in C218

## Claim

Apply the effect and settlement obligations by default in C218, its descendants, and their declared packages.
Use the observable-effect contract trait to check the operation and operands of consequential effects.
Use the matching-settlement trait to retain reservations until matching terminal evidence; unknown does not release ownership.
Inheritance adds obligations, never permissions; the no-retry policy still prohibits retry or fallback.

## Formal Claim

```lean
import BehaviorTraits.match_observable_effects_to_the_contract
import BehaviorTraits.retain_ownership_until_matching_settlement

namespace FormalSpec.C218PolicyDefaults

inductive Obligation where
  | observableEffects | retainReservation
  deriving DecidableEq, Repr

/-- From checked authored Component declarations, never a request or directory name. -/
structure ComponentPin where
  id : String
  parent : Option String

/-- Owner means the checked Component declaration or the declared package's checked owner. -/
inductive Scope where
  | component (owner : String)
  | declaredPackage (owner : String)

def Scope.owner : Scope → String
  | .component id | .declaredPackage id => id

def ancestry (pins : List ComponentPin) : Nat → String → Option (List String)
  | 0, _ => none
  | fuel + 1, id => do
    let [pin] := pins.filter (·.id == id) | none
    match pin.parent with
    | none => if id == "C00" then some [id] else none
    | some parent =>
      if id == "C00" then none else (ancestry pins fuel parent).map (id :: ·)

/-- Inheritance is additive; a local list is not an override. Unknown ancestry is not an exemption. -/
def effective (pins : List ComponentPin) (target : Scope)
    (localRules : List Obligation := []) : Option (List Obligation) := do
  let chain ← ancestry pins (pins.length + 1) target.owner
  let inherited := if chain.contains "C218" then [.observableEffects, .retainReservation] else []
  return (inherited ++ localRules).eraseDups

def allowObservedEffect (check : DeclaredBehavior.Check) : Bool :=
  DeclaredBehavior.verdict check == "allowed"

structure ReservationKey where
  owner : String
  reservation : String
  deriving DecidableEq

/-- A failed or successful but foreign observation cannot release an owned reservation. -/
def allowReservationRelease (expected : ReservationKey)
    (observed : Option (ReservationKey × Api.Settlement)) : Bool :=
  match observed with
  | some (key, terminal) => expected == key && Api.owner_can_release (some terminal)
  | none => false

inductive PolicyResult where
  | outsideScope | unverified | rejected | satisfied
  deriving DecidableEq

/-- An obligation result, not a decision about access or invocation. -/
def apply (pins : List ComponentPin) (scope : Scope) (obligation : Obligation)
    (evidence : Option Bool) : PolicyResult :=
  match effective pins scope with
  | none => .unverified
  | some rules =>
    if !rules.contains obligation then .outsideScope else
      match evidence with
      | none => .unverified
      | some false => .rejected
      | some true => .satisfied

def checkObservedEffect (pins : List ComponentPin) (scope : Scope)
    (check : Option DeclaredBehavior.Check) : PolicyResult :=
  apply pins scope .observableEffects (check.bind fun observation =>
    if allowObservedEffect observation then some true else none)

/-- Decide the requested release, not whether continued retention is conformant. -/
def checkReservationRelease (pins : List ComponentPin) (scope : Scope)
    (expected : ReservationKey) (observed : Option (ReservationKey × Api.Settlement)) : PolicyResult :=
  apply pins scope .retainReservation (some (allowReservationRelease expected observed))

end FormalSpec.C218PolicyDefaults
```