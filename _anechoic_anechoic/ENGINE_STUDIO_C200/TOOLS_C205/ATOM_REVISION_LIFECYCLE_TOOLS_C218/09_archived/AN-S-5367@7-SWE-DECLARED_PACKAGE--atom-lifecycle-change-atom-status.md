---
atom_family: SPEC
atom_id: AN-S-5367
container:
  component: C218
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: archived
  version: 7
  updated_at: '2026-12-28T16:31:25Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5367@6
---

## Summary

atom_lifecycle_change_atom_status

## Purpose

Apply the shipped Canonical Model transition to the exact Atom revision on the
Backend-admitted Project/control filesystem. Preserve the bare Atom ID and
optional explicit version contract and return the saved Ref ID in the existing
shape. Select the exact Current/explicit revision and population from disk,
never `mrt_atoms` or retained staging. Do not require a C214 persisted
Structure image, projection, startup or Ready evidence.

Resolve Model family, Role, Template, edge, validation and replacement rules.
Before mutation and under the C218 writer guard, verify the exact checked
filesystem owner placement, source, population and destination(s); validate the
complete effect plan including rekeys/archives if the edge requires them and
preserve the existing validation and warning policy. Confirm the planned file
effects through C218 only; unknown settlement remains unknown, never retried,
and file settlement asserts neither indexing nor publication.

### Internal filesystem placement

Bind the existing checked owner ports with C218's native reader/writer and
C210 RO only. Resolve a Component's unique Active declaration in the
resolved parent's native Tier/Viewpoint bucket and observe the unique matching
direct child directory beneath that parent. C00 resolves to control root.
Non-Active declarations never authorize ownership; already selected Draft or
Archived revisions remain available according to the existing selector and
Model edge. The writer derives the path from the resulting status: Active
uses the Tier/Viewpoint bucket, and Draft/Ready/Archived use the existing
owner-relative revision folders. Under C218's guard re-read all used placement
inputs and recheck every planned path, revision, occupancy and effect. Keep
existing companion placement and settlement rules.

## Formal Identity

```lean
import C218

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def endpoint_identity : EndpointIdentity := ⟨.atomLifecycle, "atom_lifecycle_change_atom_status", some .end_user_request⟩
def endpoint_id : String := "EP30"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := AtomLifecycle.Contract.access
```

## Formal Contract

```lean
def atom_lifecycle_change_atom_status : FormalSpec.Api.endpoint_contract access := AtomLifecycle.Contract.atom_lifecycle_change_atom_status
```

## Formal Solution

```lean
open AtomLifecycle.Solution

@[endpoint]
def atom_lifecycle_change_atom_status (ports : StatusPorts Contract.atom_lifecycle_change_atom_status.input.parameters)
    (request : Contract.atom_lifecycle_change_atom_status.input.parameters) : Contract.atom_lifecycle_change_atom_status.output := settle do
  -- Read shipped Model and exact on-disk revision/placement inputs via the owner ports.
  let basis ← (ports.read_basis request).mapError Subtype.val
  let move ← validate_status_request request.val basis
  let some entry := toolEntries.find? (fun candidate => candidate.identity == endpoint_identity.key)
    | throw missing_status_solution
  let candidate ← (ports.plan_destination request basis move).mapError Subtype.val
  let destination ← (validate_status_destination basis move candidate).mapError invalid_move
  let saved ← ports.apply_and_read basis move candidate destination entry.solution
  return settle_saved_status move ⟨destination.atom_id, destination.version⟩ saved
```
