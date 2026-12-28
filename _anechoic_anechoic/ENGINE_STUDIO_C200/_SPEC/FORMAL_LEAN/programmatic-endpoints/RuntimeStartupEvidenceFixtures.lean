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

def ownerActivation (change : Bool) (programOverride : Option ProjectionIdentity := none)
    (emptyConfig : Bool := false) : AdoptionObservation := Id.run do
  let initial : CheckedProgram String := ⟨loaderBinding, issuedLoader.projection, "canonical-program"⟩
  let some barrier := (arm loaderBinding issuedLoader initial : Option (Barrier String String)) | return .pending
  let marker : ObservedForeground := ⟨selected, "attempt/stage"⟩
  let (activation, inputs) : Activation × Inputs String := if change then
    let job := "model-projection"
    let publication := "model-projection/atoms"
    let projection : ProjectionIdentity := ⟨changed.model, changed.artifact⟩
    let writer : Connection .rw := ⟨⟨dbPath⟩, selected.scope.server, "C217-writer"⟩
    let issue : RefreshIssue := ⟨job, ⟨writer, publication, ⟨"SELECT true", []⟩, []⟩⟩
    let commit : RefreshCommit := ⟨⟨job, publication, selected, changed⟩, ⟨writer, publication, "native-commit"⟩⟩
    let checked : CheckedProgram String := ⟨loaderBinding, programOverride.getD projection, "effective-program"⟩
    (.changed job publication projection,
      ⟨some marker, ⟨selected, .checkedModel changed.model changed.artifact⟩, some issue, some commit, some checked⟩)
  else
    let model := if emptyConfig then .noApplicableConfig else .checkedModel selected.model selected.artifact
    (.initial, ⟨some marker, ⟨selected, model⟩, none, none, none⟩)
  let some activated := settle barrier ⟨loaderBinding, activation⟩ .observing inputs | return .pending
  return observation activated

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
