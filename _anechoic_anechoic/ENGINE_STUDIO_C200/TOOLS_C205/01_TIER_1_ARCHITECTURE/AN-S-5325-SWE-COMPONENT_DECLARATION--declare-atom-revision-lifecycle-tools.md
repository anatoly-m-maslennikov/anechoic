---
atom_family: SPEC
atom_id: AN-S-5325
container:
  component: C205
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: active
  version: 7
  updated_at: '2026-12-28T16:31:25Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5325@6
---

## Summary

Declare Atom Revision Lifecycle Tools

## Purpose

Create and maintain Atom revisions through their lifecycle. Discover, read,
write and confirm only the exact planned effects on the Backend-admitted
Project/control filesystem. Use the shipped Canonical Model and its paired
validator. Resolve placement from exact checked filesystem declarations and
carrier ancestry, not a persisted C214 Structure image. Stage 1 C218 does not
consume a DB read, staging, an Atom projection or a startup receipt. Only
C218 exercises the existing lifecycle file authority. The independent loader
may subsequently stage edits; the reply asserts file settlement only.

Run through the existing in-process tool handling contract without adding a
per-call Runtime process, public endpoint or compatibility path. Missing or
unknown settlement does not authorize retry, fallback or rollback.

### Internal filesystem placement

The C218 owner composes its native reader and writer with its existing C210
RO access; Stage 1 uses no DB read ports or other component's writer. Anchor
C00 at the exact admitted Project Declaration and map it to control root.
Check every selected child Component's unique Active Identity and native
Tier/Viewpoint source bucket against its already-checked parent; bind the
observed direct `…_<Component ID>` directory under that same parent, never
the source's directory or a synthesized display name. Recheck the same
read/inventory observations under C218's writer guard.

## Formal Identity

```lean
import StudioComponentIdentity

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C218"
  parent := "C205"
  name := "Atom Revision Lifecycle Tools"
  ordered := true
  layer := some 3
  viewpoint_whitelist := ["SWE"]
  order_number := some 1
  execution := some "In-Process"
```

## Formal Access

```lean
import C200

open FormalSpec FormalSpec.Api
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

namespace AtomLifecycle.Contract
def access : Api.Access where
  imports := [.db_adapter .ro, .file_adapter .ro, .file_adapter .rw]
  calls := []
end AtomLifecycle.Contract
```

## Formal Contract

```lean
open FormalSpec FormalSpec.Api
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

namespace AtomLifecycle.Contract



def typed_lifecycle_errors {accepted : Reply → Bool}
    (sample : { error : ExplicitError // accepted (.failed error) }) :
    Api.TypedErrorOutput { reply // accepted reply } where
  Cause := { error : ExplicitError // accepted (.failed error) }
  mapping := {
    encode := fun ⟨error, admitted⟩ => ⟨.failed error, admitted⟩
    decode := fun
      | ⟨.failed error, admitted⟩ => some ⟨error, admitted⟩
      | _ => none
    preserves_cause := fun ⟨_, _⟩ => rfl }
  witness := sample

def atom_lifecycle_create_update_atom : ApcContract access :=
  let spec := endpointContract Anechoic.Programmatic.Endpoint.atom_lifecycle_create_update_atom
  { input := .call spec.name { value // acceptsRequest spec value }
    output := { reply // acceptsReply spec reply }
    typed_errors := typed_lifecycle_errors ⟨⟨.internalError, "internal_error", "trace"⟩, by native_decide⟩
    side_effects := .from_access (.file .rw)
    traits := [.reply_correlation]
    caller := .only (spec.callers.filterMap fun
      | .component component => some (.component (displayName component))
      | _ => none) }

def atom_lifecycle_change_atom_status : ApcContract access :=
  let spec := endpointContract Anechoic.Programmatic.Endpoint.atom_lifecycle_change_atom_status
  { input := .call spec.name { value // acceptsRequest spec value }
    output := { reply // acceptsReply spec reply }
    typed_errors := typed_lifecycle_errors ⟨⟨.internalError, "internal_error", "trace"⟩, by native_decide⟩
    side_effects := .from_access (.file .rw)
    traits := [.reply_correlation]
    caller := .only (spec.callers.filterMap fun
      | .component component => some (.component (displayName component))
      | _ => none) }

end AtomLifecycle.Contract
```
