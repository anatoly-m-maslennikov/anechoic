import DbAdapter
import FileAdapter
import RuntimeSupervision
import RuntimeProjectAdmission
import RuntimeFormalDispatch
import OwnedSchemaAdmission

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
  deriving Repr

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
