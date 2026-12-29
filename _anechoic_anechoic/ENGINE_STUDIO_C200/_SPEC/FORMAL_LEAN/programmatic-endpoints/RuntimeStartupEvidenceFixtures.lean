import c201_start_project

namespace StartupReadyChecks

open Anechoic.Programmatic Anechoic.Programmatic.DatabaseStartupReview
open Lean (Json)
open Anechoic.LocalDatabase
open Anechoic.Programmatic.Endpoint (Scope)
open Anechoic.Programmatic.RuntimeProjectAdmission (StartupInputs)
open Anechoic.Programmatic.RuntimeStart (StartedProject)
open Anechoic.Programmatic.SourceLoaderWire (ProjectionIdentity)
open Anechoic.Programmatic.SourceLoaderWire.StartupAdoption

def dbPath := "/project/.anechoic_runtime/project.duckdb"
def runtimeScope : RuntimeScope := ⟨"project", "runtime", "instance"⟩
def shipped : InstalledFramework := ⟨"framework", "canonical-model", "schema", []⟩
def startupInput : BootInput :=
  { scope := runtimeScope, frameworkVersion := shipped.version, settings := "settings", manifest := "manifest"
    shippedModel := shipped.bootstrapModel, anechoicRoots := ["/project/.anechoic"], implementationRoots := []
    database := ⟨"db", "storage"⟩, dbInvocationId := "opening", startupDatabase := .fresh "create" }
def inputs : StartupInputs :=
  ⟨⟨["/project"]⟩, startupInput.settings, shipped, [⟨"/project", startupInput, ".anechoic", "AN", dbPath⟩]⟩
def request : RuntimeStart.Request :=
  ⟨runtimeScope, "/project", startupInput.frameworkVersion, startupInput.manifest,
    startupInput.settings, startupInput.shippedModel, startupInput.database⟩
def readyState : RuntimeState :=
  { stage := .anechoicRunning, config := some startupInput, startupModel := some shipped.bootstrapModel
    bootstrapManifest := some startupInput.manifest
    anechoicPin := some "stage-generation", foregroundPin := some "stage-generation"
    watcher := some ⟨runtimeScope, "watcher", startupInput.anechoicRoots, startupInput.implementationRoots⟩
    databaseOpening := some ⟨startupInput.openingCall,
      ⟨"connection", startupInput.database, runtimeScope.project, runtimeScope.runtime, runtimeScope.instanceId,
        .engineRuntime, .ro⟩⟩ }
def selected : ForegroundSelection :=
  ⟨⟨runtimeScope.project, runtimeScope.runtime, runtimeScope.instanceId, startupInput.database.name,
    startupInput.database.storageId, "server"⟩, "startup", "attempt", "stage-generation",
    shipped.bootstrapModel, "canonical-artifact"⟩
def changed : ForegroundSelection := { selected with model := "effective-model", artifact := "effective-artifact" }

def issuedLoader : SourceLoaderWire.StartExpectation :=
  ⟨⟨runtimeScope, "/project/.anechoic", startupInput.manifest, ⟨dbPath⟩, startupInput.database.storageId,
    selected.scope.server, "watcher", startupInput.anechoicRoots, some "/project/project.md"⟩,
    selected.attempt, selected.generation, ⟨selected.model, selected.artifact⟩⟩

def loaderBinding : Binding :=
  ⟨"launch", ⟨issuedLoader.project, issuedLoader.attempt_id⟩, selected⟩

def heldBarrier : Option (Barrier String String) := do
  let initial : CheckedProgram String := ⟨loaderBinding, issuedLoader.projection, "canonical-program"⟩
  let barrier ← arm loaderBinding issuedLoader initial
  return retain barrier loaderBinding.registration "queued-edit"

def ownerBarrier (barrier : Barrier String String) (prepared : PreparedBasis) (decision : AdoptionRequest)
    (change : Bool) (programOverride : Option ProjectionIdentity := none)
    (emptyConfig : Bool := false) : Option (Barrier String String) := do
  let marker : ObservedForeground := ⟨selected, "attempt/stage"⟩
  let inputs : Inputs String := if change then
    let job := "model-projection"
    let publication := "model-projection/atoms"
    let projection : ProjectionIdentity := ⟨changed.model, changed.artifact⟩
    let issue : RefreshIssue := ⟨job, ⟨dbPath⟩, selected.scope.server, selected.scope.storage, "C217-writer", publication⟩
    let commit : RefreshCommit := ⟨⟨job, publication, selected, changed⟩, ⟨"C217-writer", publication, "native-commit"⟩⟩
    let checked : CheckedProgram String := ⟨loaderBinding, programOverride.getD projection, "effective-program"⟩
    ⟨some marker, ⟨selected, .checkedModel changed.model changed.artifact⟩,
      some issue, some commit, some checked, some prepared⟩
  else
    let model := if emptyConfig then .noApplicableConfig else .checkedModel selected.model selected.artifact
    ⟨some marker, ⟨selected, model⟩, none, none, none, some prepared⟩
  settle barrier decision .observing inputs

def openingFor (owner : Component) (id : String) : OwnerReadOpening :=
  let scope : Scope := ⟨runtimeScope.project, runtimeScope.runtime, runtimeScope.instanceId⟩
  let database := startupInput.database
  let read : AccessScope := ⟨scope.project, scope.runtime, scope.instanceId, owner, database.name, "startup"⟩
  let call : DatabaseCall := ⟨id, database, ⟨read, .dbAdapter, .dbRead⟩, .openConnection .ro⟩
  ⟨id, ⟨call, scope, owner, .component .dbAdapter, ⟨scope, .component owner, .dbAdapter, "open_read"⟩,
    ⟨scope, .component .dbAdapter, .dbServer, "open_database"⟩,
    ⟨⟨read, .dbAdapter, .dbRead, .ro⟩, database, [], []⟩, none⟩,
    ⟨call, ⟨id, database, scope.project, scope.runtime, scope.instanceId, owner, .ro⟩⟩⟩


end StartupReadyChecks
