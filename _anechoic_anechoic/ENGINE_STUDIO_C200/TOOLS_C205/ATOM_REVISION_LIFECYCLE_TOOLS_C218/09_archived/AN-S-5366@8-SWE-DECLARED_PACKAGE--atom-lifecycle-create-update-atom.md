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
  version: 8
  updated_at: '2026-12-28T16:31:25Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5366@7
---

## Summary

atom_lifecycle_create_update_atom

## Purpose

Preserve the existing create/edit/revise/copy selectors, Authoring Model rules
and exact `source` reply with authored header. Resolve the source and relevant
population from the exact selected Project/control files, never `mrt_atoms`
or retained staging. Resolve Current and explicit versions per the existing
selector contract; include archives in occupied version history. A revision
preserves identity and uses the Model-admitted next version. A copy gets a
fresh identity and Model-admitted initial version. Each derived operation
creates one admitted Draft, leaving the source unchanged; refuse if the Model
requires extra effects.

Resolve the exact destination from the shipped Model and checked filesystem
placement evidence, without a C214 persisted Structure or startup gate. The
writer guard must recheck the Model/paired validator, placement declaration
and ancestry, source bytes/update marker, relevant population and exact
planned effects. Validate the complete proposed carrier and population per
`Use Declared Model`; do not guess a path, skip diagnostics, or change the
existing warning policy. Confirm only the planned owner file effects; change,
ambiguity or unknown settlement never licenses fallback or retry.

### Internal filesystem placement

Bind the existing checked owner ports with C218's native reader/writer and
C210 RO only. Resolve the exact Component chain from the control root by
checking each Active declaration's declared parent and that parent's authored
Tier/Viewpoint bucket, then observing the unique matching direct child
Component directory. C00's owning directory is control, not the directory
containing the Project Declaration. The existing writer derives the Draft
path under the resolved owner and checks the exact filename, source, effect
and occupancy. Under its guard, recheck the same Model/Project/placement,
including declaration bytes, directory identity and uniqueness; changed,
missing, duplicate or foreign input refuses the write.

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
  -- Read shipped Model and exact on-disk revision/placement inputs via the owner ports.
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
