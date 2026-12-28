import DraftC201StartupPlan
import DraftC201AtomicForeground
import RuntimeStart
import BootstrapModelSolution
import OwnedSchemaSolution
import ServingOwnership

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Foreground (PipelineReply ProjectDatabase startup_writer)
open Anechoic.Programmatic.RuntimeStart (OpenedProjectConnections)
open Anechoic.Programmatic.RuntimeProjectAdmission (ConfiguredProject)
open Anechoic.BootstrapModel (StartupBasis)
open Anechoic.LocalDatabase (Connection)
open Anechoic.SchemaInstallation.Owned (PreparedOwner requiredObjects)

def accepts_owner_setup (scope : RuntimeScope) (database : ProjectDatabase)
    (owner : String) (issued_writer : Connection .rw) (setup : PreparedOwner) : Bool :=
  let request := setup.request
  let committed := setup.database_commit
  scope == database.scope && request.schema.scope == scope &&
    request.ownership.ownerComponentId == owner && request.ownership.writer.ownerComponentId == owner &&
    request.ownership.writer.identity == issued_writer.connection_id &&
    issued_writer.matches database.writer.database database.writer.server_instance &&
    committed.connection == issued_writer && committed.transaction_id == request.schema.invocation_id ++ "/schema" &&
    !committed.commit_id.isEmpty && !setup.objects.isEmpty && setup.objects == requiredObjects owner

structure c201_owned_setup where
  owner : String
  issued_writer : Connection .rw
  settled : PreparedOwner

def record_fresh_startup_basis (installed : InstalledFramework) (project : ConfiguredProject)
    (state : RuntimeState) (connections : OpenedProjectConnections) (database : ProjectDatabase)
    (setups : List c201_owned_setup) (basis_reply : PipelineReply StartupBasis)
    (staging_writer : Connection .rw) : Option RuntimeState := do
  let boot := project.boot
  let model_setup ← setups.find? (·.owner == "C213")
  let basis ← basis_reply.result.toOption
  if !project.loader_request.valid || !validBoot installed boot || state.stage != .databaseOpen || state.config != some boot || !connections.matches project state database ||
    setups.map (·.owner) != ["C211", "C217", "C213"] ||
    (setups.map (·.issued_writer.connection_id)).eraseDups.length != setups.length ||
    !setups.all (fun entry => entry.settled.request.schema.schema_version == installed.schemaVersion &&
      accepts_owner_setup boot.scope database entry.owner entry.issued_writer entry.settled) ||
    !staging_writer.matches database.writer.database database.writer.server_instance ||
    basis.scope != boot.scope || basis.reader != connections.reader ||
    basis.schema_commit.connection != model_setup.settled.database_commit.connection ||
    basis.schema_commit.transaction_id != model_setup.settled.database_commit.transaction_id ||
    basis.schema_commit.commit_id != model_setup.settled.database_commit.commit_id then none
  else
    some { state with
      stage := .schemaReady
      startupWriter := some (startup_writer staging_writer)
      startupModel := some basis.model_pin
      startupStructure := basis.structure_basis }

/-- Correlate the Project registration to the single Studio watcher binding.
    The retained record is not a watcher and does not define the owner handoff. -/
def record_observed_c211_registration (registry : ServingRegistry) (shared_watcher_id : String)
    (state : RuntimeState) (observed : WatcherAdmission) : Option RuntimeState := do
  let boot ← state.config
  if !ownsServingProject registry boot.scope || state.stage != .schemaReady || state.watcher.isSome ||
      observed.scope != boot.scope || shared_watcher_id.trimAscii.isEmpty || observed.id != shared_watcher_id ||
      observed.anechoicRoots != boot.anechoicRoots || observed.implementationRoots != boot.implementationRoots then none
  else some { state with stage := .anechoicRunning, watcher := some observed }

/-- Bind the wire fields from independently selected startup inputs and the
    expected Studio watcher identity, never from the EP38/39 reply. -/
def project_loader_binding (project : ConfiguredProject) (issued_writer : Connection .rw)
    (shared_watcher_id : String) (project_declaration : Option String) : SourceLoaderWire.ProjectBinding :=
  ⟨project.boot.scope, admitted_anechoic_folder project, project.boot.manifest, ⟨project.database_path⟩,
    project.boot.database.storageId, issued_writer.server_instance, shared_watcher_id,
    project.boot.anechoicRoots, project_declaration⟩

def settle_project_atomic_foreground (admission : RuntimeProjectAdmission.ProjectAdmission) (state : RuntimeState)
    (assigned : LoaderIssueTable) (issued_writer : Connection .rw) (shared_watcher_id : String)
    (project_declaration : Option String) (folder : String) (projection : SourceLoaderWire.ProjectionIdentity)
    (expected : SourceLoaderWire.StartExpectation) (response : SourceLoaderWire.StartReply) :
    Option AtomicForegroundReview.CommittedForeground := do
  let project := admission.project
  let admitted := project_loader_binding project issued_writer shared_watcher_id project_declaration
  let registered ← record_observed_c211_registration admission.registry shared_watcher_id state
    ⟨admitted.scope, admitted.watcher_id, admitted.anechoic_roots, project.boot.implementationRoots⟩
  AtomicForegroundReview.recordAtomicForeground project.boot registered assigned admitted issued_writer
    projection folder expected response

/-- Validate EP39 independently of Ready; failed initial staging need not imply
    that the original registration was removed. This does not dispatch EP39. -/
def c201_loader_removal_settled (admission : RuntimeProjectAdmission.ProjectAdmission)
    (issued_writer : Connection .rw) (shared_watcher_id : String) (registration_attempt : String)
    (project_declaration : Option String) (folder : String) (expected : SourceLoaderWire.RemovalEvidence) (response : SourceLoaderWire.StopReply) : Bool :=
  ownsServingProject admission.registry admission.project.boot.scope &&
    SourceLoaderWire.accepts_removal folder expected
      (project_loader_binding admission.project issued_writer shared_watcher_id project_declaration)
      registration_attempt response

