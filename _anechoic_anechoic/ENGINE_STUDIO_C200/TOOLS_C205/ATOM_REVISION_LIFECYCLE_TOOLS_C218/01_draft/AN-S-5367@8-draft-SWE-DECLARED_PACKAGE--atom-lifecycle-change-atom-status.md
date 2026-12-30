---
atom_family: SPEC
atom_id: AN-S-5367
container:
  component: C218
tier: 2
context:
  template: declared_package
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5367@6
  - AN-S-5367@7
state:
  status: draft
  version: 8
  updated_at: '2026-12-29T21:38:14+00:00'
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

### Top-level Task and Epic status changes

For the Canonical Ticket Role `Task` with an exact `Task` or `Epic` label,
accept the existing bare `T` Atom ID argument only together with an explicit
`version`. Resolve exactly one physical revision under the selected Project
and offer only Draft to In Work (`in_work`) and In Work to Done (`done`), as
admitted by the shipped Model. Do not default the target, use a bare Ticket
lookup, or reinterpret historic queue or Active spellings in this slice.
Keep the existing Specification selectors, status spellings and reply.
Issue, Asset, nested Tickets and Project Config are not admitted here.

Resolve the Header's semantic Component under the Active ancestry rule.
Require the checked top-level Task/Epic placement at the shared control-root
`__TICKETS/TASKS` bucket. The Draft source is in `01_draft`; the destinations
are `in_work` and `done`, without a Draft filename marker. Derive the exact
filename and retain the semantic owner, ID and revision. For this slice, resolve any authored replacement reference to an exact
revision of the same Task Atom ID and semantic Component. Refuse a cross-ID
or foreign-owner replacement rather than ignore, filter or execute the
Model's additional effects. Check the complete Canonical archival result;
admit only its exact live predecessor for this same Task and own Component
and write it under `09_archived` using the explicit version. Already archived
history is not rewritten. Do not archive anything on first publication
without a predecessor or on In Work to Done. Refuse unresolved, duplicate,
foreign or ambiguous revisions or destinations before any effect; do not
move unrelated files, rename queues, renumber IDs or cross a Project.

Check the complete proposed carrier, population and replacement effects
against the selected Canonical Model using the existing scoped-validator
boundary. Keep the exact source and destination bindings distinct from
staging, projection or Model application. Guard and recheck both the
semantic Component chain and the shared physical bucket, plus the source,
relevant history, destination and every archived path. At dispatch and
readback, the shared directory alone must not stand in for the Component
owner. If the planned owner-bound effect cannot be confirmed, preserve the
existing distinction between refusal and unknown settlement; never replay,
fall back or claim a wider effect. Return the existing exact saved `ref_id`
shape. Preserve the Model warning policy; check its delivery and treatment
before adoption without changing the Specification reply.

Verify a disposable exact-version Epic Draft through In Work and Done by
reading the saved carrier, checking source removal, owner, bytes and paths.
Verify first publication, real replacement archival and unlinked In Work to
Done separately; include wrong owner, ambiguous history, occupied target and
unexpected archival refusals, and unchanged Specification behavior. None of
these authoring changes applies Project Config or switches the serving Model.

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
