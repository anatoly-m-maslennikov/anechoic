---
atom_family: SPEC
atom_id: AN-S-5318
container:
  component: C203
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5318@7
  - AN-S-5318@8
state:
  status: ready
  version: 9
  updated_at: '2026-12-30T15:57:50+00:00'
---
## Summary

Declare ANECHOIC Loader

## Purpose

Stage ANECHOIC source with schema-agnostic format parsing.

Exactly one standalone resident background C211 process runs per Studio
instance and owns exactly one shared file watcher. There are no per-Project
C211 processes or watchers. Observe only the supplied ANECHOIC roots. C201 reads the Project Declaration
directly; it does not add that carrier or its siblings to C211's subscription.
Route each observed path effect to its exact
admitted Project/Runtime/instance binding. Do not route unadmitted or
ambiguous effects, mix Projects in a batch, or give one Project's observation
or settlement any bearing on another Project's work. The watcher passes
admitted changes with their exact Project binding to its loader inside C211.
Only the watcher invokes `load_anechoic` (authored identity EP23); it is not
an IPC route, public tool, or manual call. C211 reads via C210 and stages via
C209, its only implementation imports from other Studio components. Other
components read committed data through C209; none subscribe to file events
or import C211 implementation, helpers, or types. C211's `load_anechoic`
definition and exact EP23 binding sit at the owning package entry. Capture,
file capture, staging SQL and internal types are private modules in that same
package, not a second package with a separate entry or access declaration.

Engine Runtime retains admission and startup coordination. C211 owns EP38 and
EP39 on its existing Unix socket, not their parent C203. They register or
remove only the exact admitted Project; neither controls the shared watcher
or process.

Separate registration from foreground settlement. EP38 captures once and
commits STG only. Match the exact Project/Runtime/instance, DB/writer,
registration, attempt, batch, predecessor, generation and native STG commit.
Commit staged rows, retirements, issues and checkpoint together. C211 does
not publish or attest INT/MRT and has no C217 dependency. C201 owns the
handoff and readiness. Keep only confirmed effects on refusal or unknown
settlement and retain a matched registration for EP39. Never replay an
unknown write or issue a second EP38. After a confirmed foreground commit,
the watcher drains independently of C217; a path-local fault is part of
STG settlement, not a reason to stop the registration.

First capture, file-event routing and `load_anechoic` remain owner-local.
`stop_loaders` confirms removal only for the exact Project registration and
removal invocation after loader work has settled. It does not attest shared
watcher stop or process exit, or affect another Project's work.

## Formal Identity

```lean
import StudioComponentIdentity
import C211PathCheckpoint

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
import C211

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

def c211_permit_registration := Anechoic.Programmatic.C211PathCheckpoint.permitsRegistration

/-- One C211-owned watcher, with scoped registrations rather than separate watchers.
    This is a routing model, not a new wire contract. -/
structure c211_project_registration where
  scope : RuntimeScope
  anechoic_roots : List String

structure c211_shared_watcher where
  id : String
  admitted : List c211_project_registration

def route_admitted_path (watcher : c211_shared_watcher) (path : String) : Option RuntimeScope :=
  if watcher.id.trimAscii.isEmpty || path.trimAscii.isEmpty then none
  else
    match watcher.admitted.filter (fun project =>
      withinRoots project.anechoic_roots path) with
    | [project] => some project.scope
    | _ => none

example :
    let a : RuntimeScope := ⟨"A", "runtime-A", "instance-A"⟩
    let b : RuntimeScope := ⟨"B", "runtime-B", "instance-B"⟩
    let watcher : c211_shared_watcher :=
      ⟨"studio-watcher", [⟨a, ["/a/.anechoic"]⟩, ⟨b, ["/b/.anechoic"]⟩]⟩
    route_admitted_path watcher "/a/declare-a.md" = none ∧
    route_admitted_path watcher "/b/.anechoic/edit.md" = some b ∧
    route_admitted_path watcher "/a/sibling.md" = none ∧
    route_admitted_path { watcher with admitted := [⟨a, ["/a"]⟩, ⟨b, ["/a/nested"]⟩] }
      "/a/nested/edit.md" = none := by native_decide

example : local_load_identity.name = "load_anechoic" ∧ componentAPI.isEmpty = true := ⟨rfl, rfl⟩
```
