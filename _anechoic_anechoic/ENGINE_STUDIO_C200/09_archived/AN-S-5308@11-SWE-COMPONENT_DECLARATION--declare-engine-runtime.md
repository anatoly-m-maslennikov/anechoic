---
atom_family: SPEC
atom_id: AN-S-5308
container:
  component: C200
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
state:
  status: archived
  version: 11
  updated_at: '2026-12-28T23:41:32Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5308@10
---

## Summary

Declare Engine Runtime

## Purpose

Exactly one resident C201 process runs per Studio instance, hosting Engine
Runtime and all admitted Project Runtime contexts. It follows the resident
request process trait. Engine Runtime reads one explicitly
selected Global Runtime settings carrier and each selected Project Manifest
through C210 and the Runtime parser. It starts, registers, supervises, and
explicitly stops one in-process context per admitted Project. Each context
retains its own Runtime scope and binding. It owns the Project build queue,
not the file watcher. Project Runtime contexts are not subprocesses,
distinct process roles, new Components, or public endpoints.
Across Component boundaries, Engine Runtime and its Project Runtime contexts
import only the DB Adapter (C209) and File Adapter (C210). Start the Loader
and only the Processors required by the admitted Project startup plan through
adopted owner interfaces. Do not import Loader or Processor implementation
or types, directly or through a forwarding module.

The Global settings reader accepts only the top-level TOML `enabled_projects`
array of canonical absolute roots, deduplicated in first-occurrence order. It
does not alter the Current container settings parser; an empty array selects
no default Project. At each enabled root, require exactly one regular,
non-symlink Project Declaration carrier directly in that directory. Read the
literal Project Identity and startup settings without evaluating authored
Lean. Resolve the control directory from the declared name and root-prefix
mode; it must be a canonical direct child. Verify every declaration, C210
manifest read, and binding before Project startup work. Unlisted Projects do
not start or become routable; a missing or incoherent enabled declaration
fails admission rather than inferring a default.

Engine Runtime starts and supervises one shared resident C202 DB Server per
Studio instance, not one per Project. Confirm readiness from that server's
existing health probe before starting Project Runtime contexts. Each admitted
Project has a distinct database and binding to that server instance; sharing
C202 does not share databases, connections, grants, or receipt ownership.

Before dispatch, Project Runtime checks the fixed database at
`<Project root>/.anechoic_runtime/project.duckdb`. An existing database is
opened only; a confirmed absent database is created and then opened through
C209 on the shared C202 server. There is no database path or mode setting.
Select one branch from the admitted lookup; a lookup error is not absence,
and a failed open, create, or verification never selects the other branch.
For an existing database, verify the retained schema and installed Model
basis before that Project can reach Ready. The current packaged startup uses
this retained branch; it does not depend on the historical direct staging
and separate-publication diagnostic. Local native evidence is not a released
OrbStack image qualification.

Each admitted Project Runtime, not the Engine plan, owns its singular
provision/open branch, retained-basis verification, build queue and Ready
settlement. Use the same 100 ms cadence for read-only startup observation
and formal-input hash discovery. After issuing a startup operation once,
read through C209 for that operation's exact persisted outcome on each tick
while it is pending. A missing outcome leaves the operation pending and the
Project not Ready. A tick does not re-dispatch work or impose a deadline.
Stop observing that operation on verified completion, an observed terminal
error or shutdown. Compare published formal-input hashes with the applied
hashes and dispatch newly eligible queued builds in dependency order through
adopted internal builder handoffs.
Unchanged hashes and failed or unsettled work do not cause replay. No
Stage 1 Architecture builder call is typed, so this Draft leaves that handoff
as an explicit gap rather than naming an excluded public endpoint. It records
Ready only from authoritative outcomes read through C209 from that Project's
database. The outcomes must bind this exact startup, Project Runtime instance,
database/storage, C202 server, selected generation, Model and C217 SQL
artifact. Require full foreground coverage and the correlated commit, plus each
required owner's success evidence. A stored attempt status or readable rows
alone do not establish success. Read-only observation does not dispatch work
or repeat an operation. Failure, unknown settlement, or shutdown leaves that
Project not Ready and stops its owned work without retry or replay. A project-local failure or explicit context stop invalidates that
Project's Ready evidence without changing other Projects' readiness. If the
C201 process exits, none of its hosted contexts remain Ready. If the shared
C202 instance is lost, mark the service unavailable and invalidate Ready
evidence for every Project bound to that instance. A lost server or reply is
not proof that a dispatched write failed or rolled back. Report a confirmed
Project stop only after its queue and hash checks stop and C211 confirms
removal of that Project's watcher registration and settlement of its loader
work. Do not stop the shared watcher, C211 process, or C201 process to stop
one Project. Neither a stop request nor a lost reply attests a settled stop.

Backend calls and routing, and concrete C221, C214, and C218 construction,
are not Engine Runtime or Project Runtime duties. Their owners may consume
matching Ready evidence through their own declared ports. Public MCP
contracts and routing remain unchanged. Studio retains one shared resident
Backend and one shared resident MCP, not one of either per Project. C209 and
C210 remain import-only libraries, not launched services.

Only the fresh Project Runtime branch starts the required owners for fixed
catalog installation and C213 Model and Template bootstrap. Each owner runs
its own setup, rather than Runtime importing Schema Setup or the Processor.
Correlate bootstrap with the separately settled C213 schema outcome on the
issued C213 writer, not a combined catalog outcome. The existing branch
performs neither fresh setup nor Model initialization. Runtime reads and
verifies the retained installed schema and Model basis before watcher startup. The owner
supplies its issued writer and exact pinned Table DDL or View DDL declarations;
Runtime and the library do not acquire ownership or create another owner's
objects under their own component identity. A schema receipt is not a staging
receipt: bind C211's setup and later staging to C211 authority, C217's to
C217, and C213 bootstrap installation to C213. The receipts need not share a
connection. Unknown installation settlement starts no dependent work and is
not retried. C217 verifies and installs the dynamic physical projection
before first staging on a fresh database and verifies it on reopen. The
objects are not part of fixed Schema Setup.

One standalone resident background C211 process per Studio owns one shared
watcher over admitted roots only. There are no per-Project watchers or C211
processes. Once the required owners' persisted preparation outcomes settle the basis,
Engine Runtime dispatches the ANECHOIC Loader's `start_loaders` (EP38) once
with that Project's admitted ANECHOIC folder. The Loader registers the folder
and its watcher triggers initial load. Engine Runtime does not wait for the
startup operation reply to decide Ready. It reads the correlated registration
and foreground outcome in the Project database. Stop remains separate:
accept only the Loader's `stop_loaders` (EP39) settlement for the exact
registration and stop invocation. Neither call
controls the shared watcher or process. A shared watcher identity never
authorizes another Project's roots, observations, batches, receipts or
Ready. Engine Runtime retains registration evidence for correlation only.
Its formal checks use the ANECHOIC Loader's wire contract; the caller does
not import the Loader's runtime implementation or types.
C201 launches C211 through its CLI. The inherited input pipe carries the
admitted roster and C209 grants; after opening its writers and binding its
single listener, C211 confirms the exact launch, server and writer roster on
the inherited output pipe. C201 validates that receipt before using the
EP38/39 Unix socket with JSON Lines. This confirms only the loader process,
not Project readiness. C201 correlates registration against its own admitted
binding, including the exact Project Declaration. A matching registration can
be retained for explicit removal even when the first stage fails; it cannot
make the Project Ready. Capture and subsequent watcher-to-loader events
stay inside C211; EP23 is not a cross-component call. Other components read
committed staging through C209, with no event subscription or new delivery
transport. The Active formal Runtime stop helper still expects
`StopLoadersRequest → Reply Unit`; it is not the packaged EP39 wire
correlator. Replace that formal contract with exact registration and removal
settlement before adoption.
EP39 coordination alone is not proof of watcher stop or C211 process exit.

Before first load, bind the exact checked C217 projection SQL to the
admitted Model and foreground generation. DuckDB evaluates it in the same
C202 transaction as the staging writes. Do not use separate publication for the initial projection. Only a
changed startup Model permits the one-shot C217-owned refresh through its
declared startup task on the same retained generation. Wait for its exact
persisted outcome through C209, not its success reply. While the same
registration holds continuous dispatch, prepare the exact final
projection, committed Structure, and separate tool owner basis. Retain
it before issuing the single private C211 continuation on the existing
resident IPC boundary; only a matching confirmation permits Ready.
Do not reread latest staging after continuous dispatch is released.
If the Model is unchanged, release the barrier with the initial program
and no refresh. Do not scan source again or open another watcher. Match the issued writer,
invocation and transaction, exact coverage result, and one confirmed
native commit as specified by `start_project`. C211 writes the completion
marker after checking coverage inside that same transaction. Runtime reads the
committed marker through C209; it does not depend on the opaque C202 reply
commit ID or on a second write by the Loader. A failed, pending or unknown
outcome does not make Runtime Ready; preserve any confirmed effects in the
terminal error. The required Structure outcome and tool bindings must match the
same Project and database before the public binding is exposed. Internal
admission, launch confirmation and watcher registration cannot publish Ready.

EP11 owns the database-directed Ready decision and requires matching
startup activation plus the independent Structure and tool-owner evidence.
The Component Solution's inline foreground comparison is not the installed
Ready authority and does not grant the startup task or C211 transition.

## Formal Identity

```lean
import StudioComponentIdentity

open Anechoic.Programmatic

def componentIdentity : AuthoredComponentIdentity where
  component_id := "C201"
  parent := "C200"
  name := "Engine Runtime"
  ordered := true
  layer := some 1
  viewpoint_whitelist := ["SWE"]
  order_number := some 1
  execution := some "Process"
```

## Formal Access

```lean
import C200
import Manifest
import ErrorPolicy
import EndpointAdmission
import RuntimeSupervision

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def access := (manifest .engineRuntime).contract.access
```

## Formal Contract

```lean
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

def process_lifecycle_role : String := "resident_request"

def project_build_hash_check_ms : Nat := 100

def db_adapter_access : List Access := [.dbRead, .dbWrite, .dbProvision]
def file_adapter_access : List Access := [.fileRead, .fileFind]

def component_api :=
  selectedComponentInventory
    ((activeEndpoints.filter isAdmittedEndpoint).map fun endpoint => ⟨endpoint.owner, endpoint.name⟩)
    .engineRuntime

#guard component_api.direct.any (fun entry => entry.declaration.name == "start_project")
#guard !component_api.direct.any (fun entry => entry.declaration.name == "reload_project_manifest")

abbrev c201_start_input := Unit

inductive c201_database_outcome where
  | opened_existing | created_and_opened

inductive c201_startup_outcome where
  | project_ready (database : c201_database_outcome) (publication : ForegroundReceipt)
  | failed (project : Option String) (error : SharedFailure)
  | stopped (project : String)

```

## Formal Solution

```lean
import c201_contract
import DraftC201StartupEvidence
import EndpointAdmission

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Foreground (PipelineReply)
open Anechoic.LocalDatabase (Connection)

example :
    db_adapter_calls.all (fun call =>
      (adapterAction call.owner call.name).any db_adapter_access.contains) &&
    file_adapter_calls.all (fun call =>
      (adapterAction call.owner call.name).any file_adapter_access.contains) &&
    component_api.component.direct.any (fun endpoint =>
      endpoint.name == project_readiness.name &&
      endpoint.callers.contains (.component .apiBackend) &&
      access endpoint.work) = true := by decide

example : c201_database_operations (.ok false) "/a" =
    .ok [.createAt "/a/.anechoic_runtime/project.duckdb", .openAt "/a/.anechoic_runtime/project.duckdb"] := by
  have path : c201_database_path "/a" = "/a/.anechoic_runtime/project.duckdb" := by native_decide
  rw [c201_database_operations, path] <;> rfl

example : c201_database_operations (.ok true) "/a" =
    .ok [.openAt "/a/.anechoic_runtime/project.duckdb"] := by
  have path : c201_database_path "/a" = "/a/.anechoic_runtime/project.duckdb" := by native_decide
  rw [c201_database_operations, path] <;> rfl

example : c201_database_operations (.error "lookup refused") "/a" = .error "lookup refused" := rfl

example : c201_database_path "/a/" = c201_database_path "/a" := by native_decide

example : engine_startup_plan ⟨[]⟩ [] =
    some [.read_startup_file .globalSettings, .start_shared_db_server, .await_shared_db_server_health] := rfl

example (settings : GlobalProjectSettings) (descriptor : c201_project_runtime_descriptor)
    (roots : startupProjectRoots settings = [descriptor.project.root]) :
    engine_startup_plan settings [descriptor] =
      some ((runtimeStartupReads settings).map c201_engine_startup_step.read_startup_file ++
        [.start_shared_db_server, .await_shared_db_server_health,
         .start_admitted_project_context descriptor.project.boot.scope]) := by
  simp [engine_startup_plan, roots, List.eraseDups_cons]

example (settings : GlobalProjectSettings) (a b : c201_project_runtime_descriptor)
    (roots : startupProjectRoots settings = [a.project.root, b.project.root])
    (different_projects : a.project.boot.scope.project ≠ b.project.boot.scope.project)
    (different_databases : a.project.database_path ≠ b.project.database_path) :
    engine_startup_plan settings [a, b] =
      some ((runtimeStartupReads settings).map c201_engine_startup_step.read_startup_file ++
        [.start_shared_db_server, .await_shared_db_server_health,
         .start_admitted_project_context a.project.boot.scope,
         .start_admitted_project_context b.project.boot.scope]) := by
  simp [engine_startup_plan, roots, List.eraseDups_cons,
    Ne.symm different_projects, Ne.symm different_databases]

example (settings : GlobalProjectSettings) (a b : c201_project_runtime_descriptor)
    (same : a.project.database_path = b.project.database_path) :
    engine_startup_plan settings [a, b] = none := by
  simp [engine_startup_plan, same, List.eraseDups_cons]

example (descriptor : c201_project_runtime_descriptor) :
    owns_project_queue descriptor (project_queue descriptor) = true := by
  simp [owns_project_queue, project_queue]

example (descriptor : c201_project_runtime_descriptor) (readiness : AtomicForegroundReview.AtomicReadyBinding) :
    register_returned_project_readiness descriptor ⟨descriptor.project.boot.scope, readiness⟩ =
      (readiness.foreground.publication.scope == descriptor.project.boot.scope &&
        readiness.foreground.state.config == some descriptor.project.boot &&
        readiness.foreground.database_commit.connection.database.path == descriptor.project.database_path) := by
  simp [register_returned_project_readiness]

example : project_build_hash_check_ms = 100 := rfl

example (registry : ServingRegistry) (observed : WatcherAdmission) :
    record_observed_c211_registration registry "studio-watcher" ({} : RuntimeState) observed = none := rfl

example :
    let boot := startupInput
    let registry : ServingRegistry := ⟨[boot.scope]⟩
    let state : RuntimeState := { stage := .schemaReady, config := some boot }
    let observed : WatcherAdmission :=
      ⟨boot.scope, "studio-watcher", boot.anechoicRoots, boot.implementationRoots⟩
    (record_observed_c211_registration registry "studio-watcher" state observed).isSome = true ∧
    (record_observed_c211_registration registry "other-watcher" state observed).isNone = true ∧
    (record_observed_c211_registration registry "studio-watcher" state
      { observed with scope := { boot.scope with project := "other-project" } }).isNone = true := by native_decide

example (admission : RuntimeProjectAdmission.ProjectAdmission) (state : RuntimeState) (assigned : LoaderIssueTable)
    (writer : Connection .rw) (expected : SourceLoaderWire.StartExpectation) (value : SourceLoaderWire.StartReceipt) :
    settle_project_atomic_foreground admission state assigned writer "studio-watcher" none "/a/.anechoic"
      expected.projection expected ⟨none, PipelineReply.ok value⟩ = none := by
  let binding := project_loader_binding admission.project writer "studio-watcher" none
  cases observed : record_observed_c211_registration admission.registry "studio-watcher" state
      ⟨binding.scope, binding.watcher_id, binding.anechoic_roots, admission.project.boot.implementationRoots⟩ <;>
    simp [settle_project_atomic_foreground, binding, observed, AtomicForegroundReview.recordAtomicForeground,
      SourceLoaderWire.accept_start_receipt, SourceLoaderWire.confirmed_registration]

example :
    run_project_runtime_steps [.start_owned_build_queue,
      .coordinate_loader_start ⟨"a", "runtime", "instance"⟩ "/a/.anechoic",
      .await_atomic_foreground_commit, .verify_owner_bindings_and_settle_ready]
      (fun step => match step with
        | .await_atomic_foreground_commit => .error "EP38 outcome not confirmed"
        | .verify_owner_bindings_and_settle_ready => .error "Ready binding must not start"
        | _ => .ok ()) = .error "EP38 outcome not confirmed" := rfl
```
