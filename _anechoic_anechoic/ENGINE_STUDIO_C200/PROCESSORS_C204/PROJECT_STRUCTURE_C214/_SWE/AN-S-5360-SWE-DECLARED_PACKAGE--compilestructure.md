---
atom_family: SPEC
atom_id: AN-S-5360
container:
  component: C214
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: active
  version: 5
  updated_at: '2026-12-29T00:00:00Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5360@4
---

## Summary

compileStructure

## Purpose

Build Project Structure from the committed Model and active Identity sections.

For Beta Local Release, accept the admitted literal Identity form and the
admitted typed Component and Endpoint forms actually present in the live
Project. Recognize only reviewed declaration shapes and decode their fields;
do not evaluate source code or resolve arbitrary imports to obtain Identity.
Preserve the original staged and projected carrier text and original checked
section hash. A decoded Identity is a derived value, not a rewritten section
or an alternative authority. Bind it to the exact publication, source path,
Atom revision, Template, and section hash. Require a unique compatible Model,
parent, owner and flow; an unknown or inconsistent form fails the build.
For typed Components, require the committed Model's applicable execution
and Order parameters from an explicit checked declaration on the same
basis. Do not translate architectural `layer` into an Order `number` or
infer an execution mode from a service name or the absence of a field.
If the typed Identity and its admitted companion declarations do not carry
those parameters, the owning Component declarations or the Model contract
must be revised and reviewed before the conversion is admitted.

For a later stage that expressly admits the on-demand startup build, C214
consumes the final projection from the admitted Project database. Bind it to
the original foreground marker and exact retained STG generation. If startup
changed the Model, require the matching committed reprojection on that
generation; the Canonical foreground marker alone is insufficient. The
publication transaction rechecks the selected publication, Model and compiled
identity snapshot before writing Structure and applied hashes. On success,
write `committed` at the exact C214 `(instance_id, attempt_id)` in the existing
`canon.ops_structure_attempts` table in that same transaction. Its `input_basis`
records the original foreground, exact final projection and consumed identity
basis. The published Project singleton has that identity basis and Model.
`DraftC214StartupSettlement.lean` checks the selected retained generation and
Model, requires the exact C217 completion for the changed branch, and surrounds
the guarded writes with that check and the final committed attempt insert. A
mismatch or missing input prevents publication and the committed attempt row.
Do not add another success write or table. A later authorized consumer of the
persisted outcome must match both the original attempt and final projection;
a reply, Model digest, or older Structure row does not substitute for it.

Stage 1 does not invoke this Endpoint to enable the three public tools
and does not consume a C214 Structure row, attempt, or receipt as a
prerequisite. C218 resolves and validates its native carrier placement
inside its own filesystem boundary with the shipped Canonical Model and
the existing C210 read-only surface. C214 neither supplies that placement
nor lends an import, grant, writer, or publication helper. This defers the
Stage 1 consumer requirement only; the Build Endpoint identity, access,
contract, and Solution below are unchanged.

## Formal Identity

```lean
import C214

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open FormalSpec.Api CanonBuilder StructureBuilder

def endpoint_identity : EndpointIdentity := ⟨.projectStructure, "compileStructure", some .background⟩
def endpoint_id : String := "EP26"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := StructureBuilder.access
```

## Formal Contract

```lean
def compileStructure (binding : IpcBinding) : IpcContract access where
  binding := binding
  call_scope := .project_runtime_instance
  input := .call "compileStructure"
  output := BuildReply
  typed_errors := FormalSpec.Api.Reply.typed_errors (.invalid_input "Invalid Structure build request")
  side_effects := .from_access (.db .rw)
  traits := [.derive_status_from_errors, .reply_correlation, .preserve_settlement is_unknown_commit]
  caller := .only [.component "Engine Runtime"]
```

## Formal Solution

```lean
@[endpoint]
def compileStructure (invocation : Invocation StructureBuilder.Basis) :
    BuildSolution invocation StructureBuilder.Candidate where
  owner := .projectStructure
  work := .structure invocation.basis.published_model invocation.basis.identity_snapshot
  candidate_warnings := StructureBuilder.Candidate.warnings
  publication :=
    read_inputs Anechoic.CanonAtomInputs.structure_input fun inputs =>
      compile_inputs inputs fun identities =>
        commit_publication_and_applied_hashes identities StructureBuilder.access
```
