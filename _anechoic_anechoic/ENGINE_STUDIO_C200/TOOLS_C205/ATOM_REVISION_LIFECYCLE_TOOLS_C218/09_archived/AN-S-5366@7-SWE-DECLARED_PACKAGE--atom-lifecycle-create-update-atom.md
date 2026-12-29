---
atom_family: SPEC
atom_id: AN-S-5366
container:
  component: C218
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: archived
  version: 7
  updated_at: '2026-12-27T14:13:22Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5366@6
---

## Summary

atom_lifecycle_create_update_atom

## Purpose

Create or edit the requested Atom revision. Take the admitted Project binding
from Backend, not a caller-supplied file path or a process-wide default. Find
and read the exact source revision, where applicable, and its relevant revision
population directly on that Project's filesystem. Read published Model and
Structure rows for rules and placement only. Do not select sources from the
Atom projection or require a staging, publication, or Runtime startup receipt.
Resolve the exact owner and destination; only the Atom Revision Lifecycle Tools
perform and confirm the authorized file effect. Return the existing `source`
reply with authored header text, not the Current service wrapper. The ANECHOIC
Loader independently observes and stages file updates. The reply confirms the
file effect only and does not wait for indexing or publication.

Apply the existing Endpoint operation and selector contract. Resolve the Atom
family, Role, Template, inherited sections, Properties, Relations, initial
status, editability, and revision constraints from the admitted effective
Model. Resolve owner and placement using the applicable Model rules and the
matching committed Structure, not a hard-coded directory or Template name.
The caller cannot choose a validator or bypass a formal check. Do not keep
family, Template, Role, layout, or status allowlists in the tool or transport.
Only the published Endpoint name, wire shape, explicit operation selector
and correlation rules are fixed at this boundary.

For Stage 1, the existing authoring tool also admits creating a new revision
and creating a copy from the exact source selected on disk. A revision preserves
Atom identity and uses the Model-admitted next revision, accounting for every
on-disk status including archived revisions. A copy uses a fresh Atom identity
and its Model-admitted initial revision. Either operation creates one Draft
and leaves the source unchanged. Validate the complete proposed population
and effect set, including the exact create destination. If the admitted Model
requires additional effects, refuse before dispatch. Use the existing `atom_id`,
`copy` and `edit` selectors and `source` reply, not a new public tool name.

Apply `Use Declared Model` for preflight and the owner-boundary recheck. Verify
any required update marker before editing. Recheck the exact source, relevant
on-disk revision population, and destination under the writer guard before a
file effect. Validate the proposed carrier and population against the admitted
Model and matching Structure, not against a snapshot of projected Atom rows.
Check and confirm only the planned file effects. Missing, ambiguous, or
changed required inputs are explicit errors; do not guess, fall back, or
silently skip a check. Unknown file settlement is not retried.

## Formal Identity

```lean
import C218

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def endpoint_identity : EndpointIdentity := ⟨.atomLifecycle, "atom_lifecycle_create_update_atom", some .end_user_request⟩
def endpoint_id : String := "EP29"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := AtomLifecycle.Contract.access
```

## Formal Contract

```lean
def atom_lifecycle_create_update_atom : FormalSpec.Api.endpoint_contract access := AtomLifecycle.Contract.atom_lifecycle_create_update_atom
```

## Formal Solution

```lean
open Anechoic.Model AtomLifecycle.Solution

@[endpoint]
def atom_lifecycle_create_update_atom (ports : AuthoringPorts Contract.atom_lifecycle_create_update_atom.input.parameters)
    (derived : DraftFilesystem.DerivedPorts Contract.atom_lifecycle_create_update_atom.input.parameters)
    (request : Contract.atom_lifecycle_create_update_atom.input.parameters) : Contract.atom_lifecycle_create_update_atom.output := settle do
  -- Read revision inputs on disk and read rules and placement from the published tables.
  let basis ← (ports.read_basis request).mapError Subtype.val
  unless admits_authoring_basis request.val basis.mode basis.selected do throw invalid_authoring_basis
  let schema ← (validate_model_entity basis.entity).mapError invalid_model
  match basis.mode with
  | .revise _ | .copy _ =>
    let (destination, saved) ← DraftFilesystem.deriveAndSave derived request basis schema
    return source_reply destination saved
  | .create | .edit _ =>
    let some entry := toolEntries.find? (fun candidate => candidate.identity == endpoint_identity.key)
      | throw missing_authoring_solution
    let destination ← (ports.plan_destination request basis schema).mapError Subtype.val
    unless matches_authoring_entity schema destination.revision &&
        admits_authoring_destination basis.mode basis.selected destination.revision do
      throw (invalid_model "The selected operation does not admit this destination revision.")
    let saved ← ports.apply_and_read request basis.mode schema destination entry.solution
    return source_reply destination saved
```
