---
atom_family: SPEC
atom_id: AN-S-5366
container:
  component: C218
tier: 2
context:
  template: declared_package
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5366@7
  - AN-S-5366@8
state:
  status: active
  version: 9
  updated_at: '2026-12-30T02:50:51+00:00'
---
## Summary

atom_lifecycle_create_update_atom

## Purpose

Preserve Specification create, edit, revise, and copy.
Create and edit top-level Task or Epic Drafts and C00 Model Declaration Config Drafts.
Use the selected Project and Canonical Model to validate and confirm the exact authored file effect.
No new tool, Config application, or Model switch.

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
def atom_lifecycle_create_update_atom : FormalSpec.Api.endpoint_contract access := AtomLifecycle.EP29.contract
```

## Formal Solution

```lean
open Anechoic.Model AtomLifecycle.Solution

private def unchangedSpecification (ports : AuthoringPorts AtomLifecycle.Contract.atom_lifecycle_create_update_atom.input.parameters)
    (derived : DraftFilesystem.DerivedPorts AtomLifecycle.Contract.atom_lifecycle_create_update_atom.input.parameters)
    (request : AtomLifecycle.Contract.atom_lifecycle_create_update_atom.input.parameters) : AtomLifecycle.Contract.atom_lifecycle_create_update_atom.output := settle do
  -- Read shipped Model and exact on-disk revision/placement inputs via the owner ports.
  let basis ← (ports.read_basis request).mapError Subtype.val
  unless admits_authoring_basis request.val basis.mode basis.selected do throw invalid_authoring_basis
  let schema ← (validate_model_entity basis.entity).mapError invalid_model
  unless schema.family == .spec do throw invalid_authoring_basis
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

@[endpoint]
def atom_lifecycle_create_update_atom
    (ports : AuthoringPorts AtomLifecycle.EP29.OldInput)
    (derived : DraftFilesystem.DerivedPorts AtomLifecycle.EP29.OldInput)
    (scopedPorts : AtomLifecycle.EP29.Ports)
    (request : Contract.atom_lifecycle_create_update_atom.input.parameters) : Contract.atom_lifecycle_create_update_atom.output :=
  AtomLifecycle.EP29.run (unchangedSpecification ports derived) scopedPorts request
```
