---
atom_family: SPEC
atom_id: AN-S-5318
container:
  component: C203
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: draft
  version: 6
  updated_at: '2026-12-25T23:40:27Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5318@5
---

## Summary

Declare ANECHOIC Loader

## Purpose

Stage ANECHOIC source with schema-agnostic format parsing.

Exactly one standalone resident background C211 process runs per Studio
instance and owns exactly one shared file watcher. There are no per-Project
C211 processes or watchers. Observe only admitted roots and any separately
admitted exact Project Declaration path; such a file does not admit its
parent directory or siblings. Route each observed path effect to its exact
admitted Project/Runtime/instance binding. Do not route unadmitted or
ambiguous effects, mix Projects in a batch, or give one Project's observation
or settlement any bearing on another Project's Ready. The watcher passes
admitted changes with their exact Project binding to its loader inside C211.
Only the watcher invokes `load_anechoic` (authored identity EP23); it is not
an IPC route, public tool, or manual call. C211 reads via C210 and stages via
C209, its only implementation imports from other Studio components. Other
components read committed data through C209; none subscribe to file events
or import C211 implementation, helpers, or types. C211's `load_anechoic`
definition and exact EP23 binding sit at the owning package entry. Capture,
file capture, staging SQL and internal types are private modules in that same
package, not a second package with a separate entry or access declaration.

C201 retains Project admission, startup coordination and Ready. C203's
existing EP38 `start_loaders` and EP39 `stop_loaders` take the admitted
ANECHOIC Project folder and coordinate adding or removing its registration.
Only C211 owns those effects. Neither call starts or stops the watcher or
process. After the admitted basis settles, EP38 registers the Project and
triggers the first load through the watcher; success requires the confirmed
staging transaction on the issued C211 writer. Keep
the foreground evidence pinned to the exact Project/Runtime instance,
watcher, attempt, batch and generation. For continuous intake, distinguish the raw watcher
observation from the correlated, committed staging result; only the latter
can feed publication. A missing or uncorrelated reply is not settlement.
Preserve EP23's confirmed effects and uncertainty without inferring success,
retrying or rolling back. The first publication and Ready checks continue to
use that settled evidence.

C203 owns the formal EP38/39 wire declaration, not C211's
staging implementation. Checking against that declaration adds no C203
runtime import or adapter access for C211. First capture and file-event
routing stay inside C211 and require no separate interface. The existing
EP38/39 declarations still lack a concrete owner binding that carries the
admitted folder and returns the exact registration/staging or removal
evidence. Do not fill that wire gap with an EP23 call or new endpoint.
EP39 confirmation means the exact Project registration was
removed and its loader work settled; it does not attest shared watcher stop
or process exit, or affect any other Project's Ready.

## Formal Identity

```lean
import StudioComponentIdentity

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C211"
  parent := "C203"
  name := "ANECHOIC Loader"
  ordered := true
  layer := some 3
  viewpoint_whitelist := ["SWE"]
  order_number := some 1
  execution := some "Process"
```

## Formal Access

```lean
import C200
import Manifest
import EndpointAdmission
import AnechoicLoadSolution

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def access := (Anechoic.Programmatic.manifest .anechoicLoader).contract.access

#guard Anechoic.AnechoicLoad.access.imports == [.file_adapter .ro, .db_adapter .rw]
```

## Formal Contract

```lean
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

/-- Preserve the authored package identity; it is not callable from outside C211. -/
def local_load_identity : EndpointIdentity := ⟨.anechoicLoader, "load_anechoic", some .background⟩
def componentAPI : List EndpointIdentity := []

def watcher_owner : Component := .anechoicLoader

def standalone_resident_background : Bool := true

def resident_processes_per_studio : Nat := 1
def watchers_per_studio : Nat := 1

/-- One C211-owned watcher, with scoped registrations rather than separate watchers.
    This is a routing model, not a new wire contract. -/
structure c211_project_registration where
  scope : RuntimeScope
  anechoic_roots : List String
  declaration_path : Option String := none

structure c211_shared_watcher where
  id : String
  admitted : List c211_project_registration

def route_admitted_path (watcher : c211_shared_watcher) (path : String) : Option RuntimeScope :=
  if watcher.id.trimAscii.isEmpty || path.trimAscii.isEmpty then none
  else
    match watcher.admitted.filter (fun project =>
      withinRoots project.anechoic_roots path || project.declaration_path == some path) with
    | [project] => some project.scope
    | _ => none

example :
    let a : RuntimeScope := ⟨"A", "runtime-A", "instance-A"⟩
    let b : RuntimeScope := ⟨"B", "runtime-B", "instance-B"⟩
    let watcher : c211_shared_watcher :=
      ⟨"studio-watcher", [⟨a, ["/a/.anechoic"], some "/a/declare-a.md"⟩,
        ⟨b, ["/b/.anechoic"], none⟩]⟩
    route_admitted_path watcher "/a/declare-a.md" = some a ∧
    route_admitted_path watcher "/b/.anechoic/edit.md" = some b ∧
    route_admitted_path watcher "/a/sibling.md" = none ∧
    route_admitted_path { watcher with admitted := [⟨a, ["/a"], none⟩, ⟨b, ["/a/nested"], none⟩] }
      "/a/nested/edit.md" = none := by native_decide

example : local_load_identity.name = "load_anechoic" ∧ componentAPI.isEmpty = true := ⟨rfl, rfl⟩
```
