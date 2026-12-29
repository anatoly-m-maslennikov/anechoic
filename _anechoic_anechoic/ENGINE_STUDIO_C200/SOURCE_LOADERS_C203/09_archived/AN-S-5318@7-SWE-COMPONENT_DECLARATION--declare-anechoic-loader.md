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
  status: archived
  version: 7
  updated_at: '2026-12-28T23:41:32Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5318@6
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

Engine Runtime retains Project admission, startup coordination and Ready.
ANECHOIC Loader owns `start_loaders` and `stop_loaders` and serves both on
its existing Unix socket. Source Loaders groups child Components and owns
neither endpoint. These calls register or remove one admitted Project;
neither starts or stops the shared watcher or process.

Keep registration evidence distinct from staging and publication. Foreground
success requires the confirmed combined staging and publication transaction
on the issued writer and the exact admitted projection basis. Correlate it
with the selected Project and Runtime instance, watcher, attempt, batch and
generation. Continuous intake distinguishes observations from confirmed
commits. A missing or uncorrelated reply is an explicit unsettled outcome.
Preserve only confirmed effects; do not retry or infer success. Engine Runtime
reads the persisted marker for Ready; the EP38 reply is not a substitute.

For startup only, C211 holds continuous dispatch after foreground, while
retaining ordered watcher observations on that same registration. On the
existing C201-to-C211 IPC boundary, accept the single independently issued
startup continuation for that registration and startup. Its separately
prepared basis identifies the exact final publication and matching
committed Structure attempt and basis, prepared by C201 with separately
verified tool owners while dispatch is held. The request is not its own
authority and carries no tool database handles. It opens the
barrier without a program change on the verified unchanged branch. On the
changed branch, require the exact persisted C217 completion for the
original foreground attempt and generation, and the final checked Model
and projection program; activate it exactly once before continuous
dispatch. The next staged successor names the original retained generation
as its predecessor and uses the admitted final program. Preserve the
original registration and ordered observations. Do not issue a second
EP38, rescan, add a listener, or expose a public tool. No runtime Model
change is admitted by this continuation. An explicit refusal or unknown
settlement stops startup, leaving any matched registration for EP39 only.

First capture, file-event routing and `load_anechoic` remain owner-local.
`stop_loaders` confirms removal only for the exact Project registration and
removal invocation after loader work has settled. It does not attest shared
watcher stop or process exit, or affect any other Project's Ready.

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

abbrev startup_continuation_request := Anechoic.Programmatic.SourceLoaderWire.StartupAdoption.AdoptionRequest
abbrev startup_continuation_evidence := Anechoic.Programmatic.SourceLoaderWire.StartupAdoption.AdoptionEvidence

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
