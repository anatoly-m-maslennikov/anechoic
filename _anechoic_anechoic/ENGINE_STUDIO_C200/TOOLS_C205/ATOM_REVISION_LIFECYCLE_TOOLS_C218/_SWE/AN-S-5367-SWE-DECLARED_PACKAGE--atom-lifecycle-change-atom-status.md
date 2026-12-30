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
  status: active
  version: 8
  updated_at: '2026-12-30T02:51:10+00:00'
---
## Summary

atom_lifecycle_change_atom_status

## Purpose

Preserve existing Specification status operations and their replies.
Move an exact top-level Task or Epic revision from Draft to In Work, then to Done.
Archive only the predecessor admitted by the checked rule for the same Atom and owner.
Confirm only the planned file effects; never replay an uncertain move.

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
def atom_lifecycle_change_atom_status : FormalSpec.Api.endpoint_contract access := AtomLifecycle.EP30.contract
```

## Formal Solution

```lean
open AtomLifecycle.Solution

private def unchangedSpecification (ports : StatusPorts AtomLifecycle.Contract.atom_lifecycle_change_atom_status.input.parameters)
    (request : AtomLifecycle.Contract.atom_lifecycle_change_atom_status.input.parameters) : AtomLifecycle.Contract.atom_lifecycle_change_atom_status.output := settle do
  -- Read shipped Model and exact on-disk revision/placement inputs via the owner ports.
  let basis ← (ports.read_basis request).mapError Subtype.val
  unless basis.source.family == .spec do throw (invalid_move "Expected a Specification revision")
  let move ← validate_status_request request.val basis
  let some entry := toolEntries.find? (fun candidate => candidate.identity == endpoint_identity.key)
    | throw missing_status_solution
  let candidate ← (ports.plan_destination request basis move).mapError Subtype.val
  let destination ← (validate_status_destination basis move candidate).mapError invalid_move
  let saved ← ports.apply_and_read basis move candidate destination entry.solution
  return settle_saved_status move ⟨destination.atom_id, destination.version⟩ saved

@[endpoint]
def atom_lifecycle_change_atom_status (ports : StatusPorts AtomLifecycle.EP30.OldInput)
    (scopedPorts : AtomLifecycle.EP30.Ports)
    (request : Contract.atom_lifecycle_change_atom_status.input.parameters) : Contract.atom_lifecycle_change_atom_status.output :=
  AtomLifecycle.EP30.run (unchangedSpecification ports) scopedPorts request
```
