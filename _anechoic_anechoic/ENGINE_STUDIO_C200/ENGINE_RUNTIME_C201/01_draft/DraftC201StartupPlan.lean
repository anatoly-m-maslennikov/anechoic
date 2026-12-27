import DbAdapter
import FileAdapter
import RuntimeSupervision
import RuntimeProjectAdmission
import RuntimeFormalDispatch
import OwnedSchemaAdmission
import DraftC201AtomicToolBinding

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic.RuntimeProjectAdmission (ConfiguredProject)
open Anechoic.SchemaInstallation.Owned (requiredObjects)

structure c201_project_runtime_descriptor where
  admission : RuntimeProjectAdmission.ProjectAdmission
  /-- Result of checking only the fixed database path before dispatch. -/
  existing_database_at_path : Except String Bool

def c201_project_runtime_descriptor.project (descriptor : c201_project_runtime_descriptor) : ConfiguredProject :=
  descriptor.admission.project

inductive c201_engine_startup_step where
  | read_startup_file (input : RuntimeStartupRead)
  | start_shared_db_server
  | await_shared_db_server_health
  | start_admitted_project_context (scope : RuntimeScope)
  | register_returned_readiness (scope : RuntimeScope)
  deriving Repr

inductive c201_project_runtime_step where
  | provision_and_open_fresh (database_path : String)
  | open_existing (database_path : String)
  | install_fresh_schema (owner : String) (objects : List DataObject)
  | initialize_fresh_model
  | verify_retained_schema_and_model
  | bind_verified_c217_program
  | start_owned_build_queue
  | coordinate_loader_start (scope : RuntimeScope) (anechoic_folder : String)
  | await_atomic_foreground_commit
  | verify_owner_bindings_and_settle_ready
  deriving DecidableEq, Repr

structure c201_project_runtime_result where
  scope : RuntimeScope
  readiness : AtomicForegroundReview.AtomicReadyBinding

def db_adapter_calls : List Contract := [provision_database, open_read, read_sql, open_write, write_sql]
def file_adapter_calls : List Contract := [open_file_read, read_file, find_files]

/-- Later builder dispatch is an adopted internal handoff, not a Stage 1 public call.
    No typed internal Architecture-builder call exists, so that later handoff remains a gap. -/
abbrev c201_adopted_builder_handoff := RuntimeFormalDispatch.Handoff

def project_queue (descriptor : c201_project_runtime_descriptor) : RuntimeFormalDispatch.Queue :=
  { scope := descriptor.project.boot.scope }

def owns_project_queue (descriptor : c201_project_runtime_descriptor) (queue : RuntimeFormalDispatch.Queue) : Bool :=
  queue.scope == descriptor.project.boot.scope

/-- Plan shared DB startup before starting the admitted in-process contexts. -/
def engine_startup_plan (settings : GlobalProjectSettings) (descriptors : List c201_project_runtime_descriptor) :
    Option (List c201_engine_startup_step) :=
  let project_ids := descriptors.map (·.project.boot.scope.project)
  let database_paths := descriptors.map (·.project.database_path)
  if descriptors.map (·.project.root) != startupProjectRoots settings ||
      project_ids.eraseDups.length != project_ids.length ||
      database_paths.eraseDups.length != database_paths.length then none
  else some ((runtimeStartupReads settings).map c201_engine_startup_step.read_startup_file ++
    [.start_shared_db_server, .await_shared_db_server_health] ++
    descriptors.map (fun descriptor => .start_admitted_project_context descriptor.project.boot.scope))

def c201_database_path (root : String) : String :=
  root ++ (if root.endsWith "/" then "" else "/") ++ ".anechoic_runtime/project.duckdb"

def c201_database_operations (present : Except String Bool) (root : String) :
    Except String (List RuntimeDatabaseStart) :=
  runtimeDatabaseStartup (c201_database_path root) present

def admitted_anechoic_folder (project : ConfiguredProject) : String :=
  project.root ++ (if project.root.endsWith "/" then "" else "/") ++ project.anechoic_folder

def project_runtime_startup_plan (descriptor : c201_project_runtime_descriptor) :
    Except String (List c201_project_runtime_step) := do
  let project := descriptor.project
  if !project.loader_request.valid then throw "Invalid admitted Project loader inputs"
  if project.database_path != c201_database_path project.root then
    throw "Admitted database is not at the fixed Project path"
  let operations ← c201_database_operations descriptor.existing_database_at_path project.root
  match operations with
  | [.createAt _, .openAt _] => pure ([.provision_and_open_fresh project.database_path] ++
      (["C211", "C217", "C213"].map fun owner => .install_fresh_schema owner (requiredObjects owner)) ++
      [.initialize_fresh_model, .bind_verified_c217_program, .start_owned_build_queue,
       .coordinate_loader_start project.boot.scope (admitted_anechoic_folder project), .await_atomic_foreground_commit,
       .verify_owner_bindings_and_settle_ready])
  | [.openAt _] => pure [.open_existing project.database_path, .verify_retained_schema_and_model,
       .bind_verified_c217_program, .start_owned_build_queue,
       .coordinate_loader_start project.boot.scope (admitted_anechoic_folder project),
       .await_atomic_foreground_commit, .verify_owner_bindings_and_settle_ready]
  | _ => throw "Invalid admitted Project database branch"

def register_returned_project_readiness (descriptor : c201_project_runtime_descriptor)
    (result : c201_project_runtime_result) : Bool :=
  let ready := result.readiness.foreground
  result.scope == descriptor.project.boot.scope && ready.publication.scope == result.scope &&
    ready.state.config == some descriptor.project.boot &&
    ready.database_commit.connection.database.path == descriptor.project.database_path

def engine_register_project_runtime (descriptor : c201_project_runtime_descriptor)
    (result : c201_project_runtime_result) : Option c201_engine_startup_step :=
  if register_returned_project_readiness descriptor result then
    some (.register_returned_readiness result.scope)
  else none

def run_project_runtime_steps (steps : List c201_project_runtime_step)
    (perform : c201_project_runtime_step → Except String Unit) : Except String Unit :=
  steps.forM perform

