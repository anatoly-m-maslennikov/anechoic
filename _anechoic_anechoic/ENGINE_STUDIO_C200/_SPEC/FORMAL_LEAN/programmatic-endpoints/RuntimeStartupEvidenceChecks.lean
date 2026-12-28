import RuntimeStartupEvidenceFixtures
import DraftC214StartupSettlement

namespace StartupReadyChecks
open Lean (Json)
open Anechoic.StructureStartupReview
open Anechoic.LocalDatabase
open Anechoic.Programmatic Anechoic.Programmatic.DatabaseStartupReview
open Anechoic.Programmatic.RuntimeStart (StartedProject)

def stringRows (cols : List String) (rows : List (List String)) : QueryRows :=
  ⟨cols.map (⟨·, "VARCHAR"⟩), rows.map (·.map Json.str)⟩

def reader : Connection .ro := ⟨⟨dbPath⟩,"server","connection"⟩

def rowsFor (change : Bool) (case : String) (call : ReadRequest) : Except String QueryRows := do
  if call.connection != reader then throw "unexpected reader"
  let target := if change then changed else selected
  let sql := call.statement.sql
  let args := call.statement.parameters
  if (sql.splitOn "anechoic_loader.stg_ops_load_attempts").length == 2 && args == [.str "attempt"] then
    pure (stringRows ["status", "attempt_id", "generation", "startup_id", "project_id", "runtime_id", "instance_id",
      "database_id", "storage_id", "server_instance", "model_sha256", "artifact_sha256", "stage_transaction_id"]
      (if case == "no-marker" then [] else [["done", "attempt", "stage-generation", "startup", "project", "runtime", "instance",
        "db", "storage", "server", selected.model, selected.artifact, "attempt/stage"]]))
  else if case == "no-marker" then throw "read after missing marker"
  else if case.startsWith "config-" && (sql.splitOn "Header.Directive.Project Config.Viewpoint").length == 3 then
    if args.getLast? != some (.str "checked-layout") then throw "wrong selected layout"
    let roster := if case == "config-applicable" then "[{}]" else if case == "config-invalid" then "null" else "[]"
    pure (stringRows ["roster", "templates"] (if case == "config-absent" then [] else [[roster, "templates-pin"]]))
  else if !case.startsWith "config-" && (sql.splitOn "canon.ops_model_attempts").length == 2 && args == [.str "instance", .str "model-job"] then
    if case == "read-failed" then throw "read failed"
    let input := "{\"foreground_attempt\":\"attempt\",\"generation\":\"stage-generation\",\"canonical_model\":\"canonical-model\",\"canonical_artifact\":\"canonical-artifact\"}"
    pure (stringRows ["attempt_id", "status", "input_basis", "model", "artifact", "installed_model"]
      (if case == "no-model" then [] else [["model-job", "committed", input, target.model,
        if case == "wrong-artifact" then "unverified" else target.artifact, target.model]]))
  else if change && case != "no-model" && (sql.splitOn "atom_processor.ops_startup_reprojection").length == 2 && args == [.str "model-projection"] then
    pure (stringRows ["projection_job", "foreground_attempt_id", "model_sha256", "artifact_sha256"]
      (if case == "no-refresh" then [] else [["model-projection", if case == "wrong-foreground" then "other" else "attempt",
        target.model, target.artifact]]))
  else if case != "no-refresh" && case != "no-model" &&
      (sql.splitOn "canon.ops_structure_attempts").length == 2 && args == [.str "instance", .str "structure-job"] then
    let job := if change then some "model-projection" else none
    let input : StartupPublication := ⟨runtimeScope, "startup", "db", "storage", "server", "attempt", "stage-generation",
      selected.model, selected.artifact, target.model, target.artifact, job⟩
    let steps ← startupPublication input "structure-job" "identity" [⟨"SELECT true",[]⟩]
    let some (Json.str basis) := steps.getLast?.bind (fun step => step.parameters[2]?) | throw "missing issued input basis"
    pure (stringRows ["instance_id","attempt_id","status","input_basis","structure_basis","model_basis","identity_basis"]
      (if case == "no-structure" then [] else [["instance","structure-job","committed",basis,"structure",
        if case == "old-structure" then selected.model else target.model,"identity"]]))
  else throw "unexpected dependent read"

def evidence (change : Bool) (case : String) : StartupObservations :=
  let effective := if change then changed else selected
  let pin := if change then "model-projection/atoms" else "attempt/stage"
  let result : ForegroundReceipt := ⟨runtimeScope, .atomProjection, shipped.version,
    effective.model, startupInput.manifest, effective.generation, pin⟩
  { reader := reader, canonical := selected
    projection := ⟨some (if case.startsWith "config-" then .checkEmptyConfig "checked-layout" else .issued "model-job" effective.artifact),
      if change then some "model-projection" else none, rowsFor change case⟩
    structureAttempt := some "structure-job"
    lifecycle := some ⟨"/project", "/project/.anechoic", result, "structure", openingFor .atomLifecycle "C218"⟩
    query := some (openingFor .workbench "C221") }

def call (state : RuntimeState) (progress : StartupProgress) : RuntimeEndpoint.Reply StartedProject := do
  let project ← RuntimeProjectAdmission.admit_enabled_project inputs {} "trace" ⟨"/project", startupInput.manifest⟩
  _root_.start_project shipped project project.registry state progress "trace" request

def okReady (change : Bool) (proof : StartupObservations) : Bool :=
  match call readyState (.ok (some proof)) with
  | .ok ⟨state, .ready output⟩ => state.apiReady && output.anechoicGeneration == selected.generation &&
      output.model == (if change then changed.model else selected.model)
  | _ => false

#guard okReady false (evidence false "exact") && okReady true (evidence true "exact")
#guard ["no-marker", "no-model", "no-refresh", "no-structure"].all fun case =>
  match call readyState (.ok (some (evidence true case))) with
  | .ok ⟨state, .starting⟩ => !state.apiReady
  | _ => false
#guard ["read-failed", "wrong-artifact", "wrong-foreground", "old-structure"].all fun case =>
  match call readyState (.ok (some (evidence true case))) with
  | .error (.internal_error .invalid_settings_basis "trace") => true
  | _ => false

#guard okReady false (evidence false "config-empty")
#guard ["config-applicable", "config-invalid", "config-absent"].all fun case =>
  match call readyState (.ok (some (evidence false case))) with
  | .error (.internal_error .invalid_settings_basis "trace") => true
  | _ => false

#guard match call {} (.ok none) with
  | .ok ⟨state, .starting⟩ => state.stage == .modelLoaded && !state.apiReady && state.config == some startupInput
  | _ => false
#guard let retired : RuntimeState := { stage := .terminated, stoppedScope := some runtimeScope }
  match call retired (.ok none) with
  | .error (.invalid_input _) => true
  | _ => false
#guard
  let result := do
    let project ← RuntimeProjectAdmission.admit_enabled_project inputs {} "trace" ⟨"/project", startupInput.manifest⟩
    _root_.start_project shipped project {} {} (.ok none) "trace" request
  match result with
  | .error (.invalid_input _) => true
  | _ => false
#guard
  let foreign := { request with database := { startupInput.database with storageId := "foreign-storage" } }
  let result := do
    let project ← RuntimeProjectAdmission.admit_enabled_project inputs {} "trace" ⟨"/project", startupInput.manifest⟩
    _root_.start_project shipped project project.registry {} (.ok none) "trace" foreign
  match result with
  | .error (.invalid_input _) => true
  | _ => false
#guard let prior := (evidence true "exact").lifecycle.map (·.foreground)
  let inlineState : RuntimeState := { readyState with foreground := prior }
  !(call inlineState (.ok none)).isOk

end StartupReadyChecks
