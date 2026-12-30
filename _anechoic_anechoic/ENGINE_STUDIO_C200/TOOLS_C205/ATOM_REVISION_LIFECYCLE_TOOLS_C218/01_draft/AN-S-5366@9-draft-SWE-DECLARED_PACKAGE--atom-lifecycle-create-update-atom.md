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
  status: draft
  version: 9
  updated_at: '2026-12-29T21:48:41+00:00'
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

### Top-level Task and Epic Drafts

For direct create and exact in-place Draft edit only, admit the Canonical
Ticket Role `Task` with an explicit `Task` or `Epic` label and the existing
`T` Atom ID namespace. The Header names one Component in the selected Project
as the semantic container. Resolve that Component under the Active ancestry
rule above; neither the request nor the shared path proves ownership. Reject
an Atom container or an unresolved, duplicate, inactive or foreign Component.
This exception does not admit Issues, Assets, Project Config, Ticket copy or
revision, nested Tickets or a status change.

The physical destination is the one shared `__TICKETS/TASKS/01_draft` bucket
relative to the selected control root, not a subdirectory of the semantic
Component. Retain the resolved Component in the Header and use the Task or
Epic filename with the exact Draft revision marker. Under the writer guard,
revalidate the control root and exact bucket ancestry and identity, Component
declaration and ancestry, same-ID physical carriers across Draft, queue,
Current and Archive paths, and exact destination occupancy. Refuse ambiguous
owner or inventory, indirection outside control, invalid role/label/ID, or
unexpected occupancy. Do not relocate queues, renumber history, or allow a
peer to satisfy an input. Create saves one new Draft. Edit requires the exact
Draft Ref and `expected_updated_at`, preserves identity, owner and status, and
settles only the confirmed Draft file effect.

Use the selected shipped Canonical Model through C218 `DecisionBasis` and its
paired validator, which invokes C217 `BootstrapCarrierValidation.validateOwnedCandidate`.
Preserve the existing Specification branch. Resolve the Task Template and
Role from that compiled Model and require the Role's `T` marker; do not add
an authored Role field. Validate the complete normalized candidate and
relevant population. Preserve the Model's warning policy, including optional
Priority and the Task, Decomposition and Definition of Done sections. Report
warnings as bounded, sanitized C218 technical diagnostics on the configured
Studio operator stream, following `AN-S-5839`, `AN-S-5187` and `AN-S-1902`.
Use the selected Project prefix, exact Draft Ref, operation, outcome and
correlation so the Operator can associate the warning with its invocation.
Separate stable diagnostic codes and section names from raw authored text.
Do not treat warnings or logging failure as write failure, hide logging
failure, or alter the public `source` reply. Retained projection, Header-only validation and
rendering do not establish scoped authoring admission. Verify actual Task and
Epic carrier acceptance, missing or wrong Role, invalid label, wrong owner,
namespace collision and stale edit refusals, and unchanged Specification
verdicts before adopting this exception. Keep the exact source reply and
existing writer confirmation. This Draft grants no new cross-owner access.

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
