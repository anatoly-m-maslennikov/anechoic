---
atom_family: SPEC
atom_id: AN-S-5308
container:
  component: C200
tier: 1
context:
  template: component_declaration
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5308@11
  - AN-S-5308@12
  - AN-S-5308@13
  - AN-S-5308@14
state:
  status: ready
  version: 15
  updated_at: '2026-12-30T15:57:50+00:00'
---
## Summary

Declare Engine Runtime

## Purpose

One resident C201 process per Studio owns exact in-process admitted Project
Runtime contexts and the Project build queue, not the shared file watcher.
C201 imports only C209 and C210 across Component boundaries; use existing
owner operations, not their runtime implementation or types. Keep one
resident C202, C211, Backend, and MCP per Studio, with independent Project
bindings and no fallback to Current.

Read the explicit Global settings and Project Manifest through C210. The
TOML top-level `enabled_projects` lists canonical absolute roots, deduplicated
in first-occurrence order; empty lists admit none. At each enabled root
require exactly one regular non-symlink Project Declaration carrier directly
in that directory. Read literal Project identity and startup settings without
evaluating authored Lean. Resolve the canonical direct-child control root
from the declaration's name and root-prefix mode; verify each declaration,
manifest read and binding before Project work. Keep the existing shared C202
process health check and C211 launch confirmation; neither is a Project state.

The admitted lookup chooses one branch at `<Project root>/.anechoic_runtime/project.duckdb`:
open existing, or create then open if confirmed absent. Errors never select
the other branch. The fresh branch uses the existing component-owned schema
and shipped Canonical Model/Template installation. The retained branch
verifies the existing schema and shipped Canonical basis without repair or
a fresh install. Both branches require separate C217 settlement. Setup does
not transfer writer authority. Authored Project Config is neither edited nor
applied; dynamic Model work and startup reprojection are deferred. Keep the
100 ms formal-input hash cadence separate from startup; it is not a startup
observation path and must not apply deferred Model work.

For each admitted Project, invoke EP38 once with the canonical Project
folder, resolved ANECHOIC folder, Project prefix, and admitted DB binding.
C201 reads and uses the Project Declaration directly; it does not add its
path to the watcher scope. C211 registers and settles STG only. Its receipt
is not a regular projection or readiness signal.

C201 accepts a confirmed foreground STG receipt only if the Project, Runtime,
instance, DB, writer, registration, attempt, predecessor, generation and native
commit match the issued work and authoritative retained STG state. Give C217
the exact admitted identity, root, DB and foreground STG generation directly.
C217 publishes INT/MRT on its own writer. C201 marks the Project Ready only
after matching C217's identity, DB, generation and confirmed publication
commit. A refused, unknown or mismatched receipt never marks Ready.

Switch the private contracts for C201, C211 and C217 together; do not read
the old combined receipt as either new receipt. C217 discovers later
retained generations from durable STG state; any notification is only a
wakeup. C211 does not call, wait for or attest projection. Retain the
matched C211 registration for EP39; stop only the exact Project's queue,
hash work and registration. Keep unknown outcomes distinct. C221 reads
the selected DB for `query_run`; C218 lifecycle file effects are separate.

For an MCP-serving launch, require the explicit `mcp_project_folders` table
in the trusted Global Runtime settings. Keys are the exact canonical roots
from `enabled_projects` in the Runtime namespace. Each value is the exact
canonical absolute Project folder path on the client host, supplied by the
trusted launcher from the matching mount, not read from network input.
Validate the table against the enabled roots before preparing Projects or
opening databases: require each root exactly once, one distinct host folder
per root, no extra roots, and no implicit identity mapping. A host-native
launcher can state the same path on both sides explicitly. This mapping
does not change Project, control, database or EP38/EP39 scope.

From that same Global Runtime settings snapshot, read the optional top-level
`mcp_port`. Use the integer `7777` only when the property is absent. Accept
integers from 1 through 65535. Refuse zero, malformed, out-of-range, Boolean
or string values before admitting any Project or opening a database. A
disposable native fixture allocates a loopback port outside the Runtime and
supplies its positive number explicitly. No separate command-line port override, retry or
fallback port. Project Config is not the source of this setting.

After the ordinary starts succeed, bind the host paths to the matching
private admitted Project bindings for C207 and start the MCP listener on
the checked settings port; credentials and Runtime instance IDs remain
internal. The launch session record reports the actual bound MCP port and
host folders, not Project credentials or Runtime instances. A separate
host publisher may select a different host port but routes to the exact
configured container listener and preserves trusted loopback publication.
Do not change the installed Stage 1 host `7777` to container `8000` mapping
until a new candidate passes the required local release and its installation
is authorized. The user-facing MCP path and selector do not change. Do not derive an
authoritative path from HTTP, infer an alias, expose a Docker control socket
or change the C206/C201 private tool routing or settlement.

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
    (activeEndpoints.map fun endpoint => ⟨endpoint.owner, endpoint.name⟩)
    .engineRuntime

#guard component_api.direct.any (fun entry => entry.declaration.name == "start_project")
#guard !component_api.direct.any (fun entry => entry.declaration.name == "reload_project_manifest")
#guard !component_api.direct.any (fun entry => entry.declaration.name == "project_readiness")

structure c201_intake_registration where
  binding : RuntimeScope
  project_folder : String
  anechoic_folder : String
  project_prefix : String
  database_binding : String

def c201_c217_project_basis (admitted : c201_intake_registration) : RuntimeScope × String :=
  (admitted.binding, admitted.project_folder)

namespace C201ProjectionHandoff

structure Target where
  project : String
  runtime : String
  instanceId : String
  database : String
  root : String
  generation : Nat
  deriving DecidableEq

structure Publication where
  target : Target
  commitId : String

def mayMarkReady (staged : Option Target) (published : Option Publication) : Bool :=
  match staged, published with
  | some target, some receipt => receipt.target == target && !receipt.commitId.isEmpty
  | _, _ => false

private def target : Target := ⟨"p", "r", "i", "db", "/p", 4⟩
#guard mayMarkReady (some target) (some ⟨target, "publish-4"⟩)
#guard !mayMarkReady (some target) none
#guard !mayMarkReady none (some ⟨target, "publish-4"⟩)
#guard !mayMarkReady (some target) (some ⟨{ target with generation := 3 }, "publish-3"⟩)
#guard !mayMarkReady (some target) (some ⟨{ target with database := "other" }, "publish-4"⟩)
#guard !mayMarkReady (some target) (some ⟨target, ""⟩)

end C201ProjectionHandoff

abbrev c201_start_input := Unit

```

## Formal Solution

```lean
import c201_contract
import DraftC201CanonicalPlan
import EndpointAdmission

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Foreground (PipelineReply)
open Anechoic.LocalDatabase (Connection)

example :
    db_adapter_calls.all (fun call =>
      (adapterAction call.owner call.name).any db_adapter_access.contains) &&
    file_adapter_calls.all (fun call =>
      (adapterAction call.owner call.name).any file_adapter_access.contains) = true := by decide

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

example : project_build_hash_check_ms = 100 := rfl


inductive McpListenerPortSetting where
  | absent
  | integer (value : Int)
  | malformed

def mcp_listener_port : McpListenerPortSetting → Option Nat
  | .absent => some 7777
  | .malformed => none
  | .integer n => if 1 ≤ n && n ≤ 65535 then some n.toNat else none

#guard mcp_listener_port .absent == some 7777
#guard mcp_listener_port (.integer 17870) == some 17870
#guard (mcp_listener_port (.integer 0)).isNone
#guard (mcp_listener_port .malformed).isNone
#guard (mcp_listener_port (.integer (-1))).isNone
#guard mcp_listener_port (.integer 65535) == some 65535
#guard (mcp_listener_port (.integer 65536)).isNone

```
