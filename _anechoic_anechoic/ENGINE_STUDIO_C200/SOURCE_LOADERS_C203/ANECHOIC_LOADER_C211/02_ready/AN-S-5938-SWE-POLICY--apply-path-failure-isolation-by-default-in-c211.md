---
atom_family: SPEC
atom_id: AN-S-5938
container:
  component: C211
tier: 2
context:
  template: policy
  viewpoint: SWE
state:
  status: ready
  version: 1
  updated_at: '2026-12-30T09:49:27+00:00'
---
## Summary

Apply path failure isolation by default in C211

## Claim

Apply AN-S-5936@1 by default to admitted path batches in C211, its
subcomponents, and their declared packages, including EP23 and EP38.
Plan all path outcomes even if every path fails. A confirmed batch with
path issues keeps draining without waiting for MRT. Reuse the trait's
formal claim; inheritance adds no permissions. Unknown ownership is
unverified, not an exemption.

## Formal Claim

```lean
import BehaviorTraits.isolate_path_failures_within_a_batch

namespace FormalSpec.C211IntakeDefaults

open PathFailureIsolation

inductive Operation where
  | loadBatch | registerAndLoad | other
  deriving BEq

/-- The caller supplies a checked chain from the target's owner to its root.
    Unknown ownership is unverified, not a policy exemption. -/
def applies (owners : Option (List String)) (operation : Operation) : Option Bool := do
  let chain ← owners
  if chain.isEmpty then none else
    some (chain.contains "C211" && (operation == .loadBatch || operation == .registerAndLoad))

def satisfies (owners : Option (List String)) (operation : Operation)
    (observed : List Observation) (committed : List Effect)
    (confirmed watcherMayDrain : Bool) : Prop :=
  match applies owners operation with
  | none => False
  | some false => True
  | some true => isolatesPathFailures observed committed confirmed watcherMayDrain

#guard applies (some ["C211", "C203", "C200", "C00"]) .loadBatch == some true
#guard applies (some ["C211", "C203", "C200", "C00"]) .registerAndLoad == some true
#guard applies (some ["child", "C211", "C203", "C200", "C00"]) .loadBatch == some true
#guard applies (some ["C218", "C205", "C200", "C00"]) .loadBatch == some false
#guard applies (some ["C211", "C203", "C200", "C00"]) .other == some false
#guard (applies none .loadBatch).isNone

end FormalSpec.C211IntakeDefaults
```