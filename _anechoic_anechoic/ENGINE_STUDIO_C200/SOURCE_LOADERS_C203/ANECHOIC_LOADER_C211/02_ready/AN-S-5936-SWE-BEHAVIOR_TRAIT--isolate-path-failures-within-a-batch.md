---
atom_family: SPEC
atom_id: AN-S-5936
container:
  component: C211
tier: 2
context:
  template: behavior_trait
  viewpoint: SWE
state:
  status: ready
  version: 1
  updated_at: '2026-12-29T23:30:32Z'
---

## Summary

Isolate path failures within a batch

## Claim

A broken admitted file or directory produces one ingestion issue for that path and retires its affected current STG rows, including descendants of an unavailable directory. Retirement closes validity intervals without erasing history. Other paths still stage in order. Commit staging, retirements, and issues together. A confirmed batch with path issues must not freeze its watcher or wait for projection. A path fault is not a database settlement failure.

## Formal Claim

```lean
import Lean

namespace FormalSpec.PathFailureIsolation

inductive Affected where
  | file (path : String)
  | subtree (path : String)
  deriving DecidableEq

inductive Observation where
  | captured (path : String)
  | removed (affected : Affected)
  | rejected (affected : Affected) (code : String)

inductive Effect where
  | stage (path : String)
  | retire (affected : Affected)
  | retireAndIssue (affected : Affected) (code : String)
  deriving DecidableEq

def classify : Observation → Effect
  | .captured path => .stage path
  | .removed affected => .retire affected
  | .rejected affected code => .retireAndIssue affected code

def isolatesPathFailures (observed : List Observation) (committed : List Effect)
    (confirmed watcherMayDrain : Bool) : Prop :=
  confirmed = true → committed = observed.map classify ∧ watcherMayDrain = true

theorem rejectedPreservesOtherWork (before after : List Observation)
    (affected : Affected) (code : String) :
    (before ++ .rejected affected code :: after).map classify =
      before.map classify ++ .retireAndIssue affected code :: after.map classify := by
  simp [classify]

example : isolatesPathFailures
    [.rejected (.subtree "/p/lost") "CARRIER_READ_FAILED", .captured "/p/AN-good.md"]
    [.retireAndIssue (.subtree "/p/lost") "CARRIER_READ_FAILED", .stage "/p/AN-good.md"]
    true true := by
  intro _
  exact ⟨rfl, rfl⟩

example : isolatesPathFailures
    [.removed (.file "/p/removed"), .rejected (.file "/p/raced") "CARRIER_VANISHED"]
    [.retire (.file "/p/removed"), .retireAndIssue (.file "/p/raced") "CARRIER_VANISHED"]
    true true := by
  intro _
  exact ⟨rfl, rfl⟩

end FormalSpec.PathFailureIsolation
```
