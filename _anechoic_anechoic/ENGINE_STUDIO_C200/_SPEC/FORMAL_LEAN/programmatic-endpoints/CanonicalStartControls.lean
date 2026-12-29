import c201_start_project

open FormalSpec Anechoic.Programmatic
open Anechoic.Programmatic.RuntimeProjectAdmission (StartupInputs)
open Anechoic.Programmatic.CanonicalStart (afterStart)

private def scope : RuntimeScope := ⟨"project", "runtime", "instance"⟩
private def installedFixture : InstalledFramework := ⟨"framework", "canonical-model", "schema", []⟩
private def boot : BootInput :=
  { scope := scope, frameworkVersion := installedFixture.version, settings := "settings", manifest := "manifest"
    shippedModel := installedFixture.bootstrapModel, anechoicRoots := ["/project/.anechoic"], implementationRoots := []
    database := ⟨"db", "storage"⟩, dbInvocationId := "opening", startupDatabase := .fresh "create" }
private def inputs : StartupInputs :=
  ⟨⟨["/project"]⟩, boot.settings, installedFixture,
    [⟨"/project", boot, ".anechoic", "AN", "/project/.anechoic_runtime/project.duckdb"⟩]⟩
private def request : RuntimeStart.Request :=
  ⟨scope, "/project", boot.frameworkVersion, boot.manifest, boot.settings, boot.shippedModel, boot.database⟩

#eval show IO Unit from do
  let .ok admitted := RuntimeProjectAdmission.admit_enabled_project inputs {} "trace" ⟨"/project", boot.manifest⟩
    | throw (IO.userError "Admit fixture")
  let log ← IO.mkRef ([] : List String)
  let owner : CanonicalStart.StartOperation := fun exact => do
    log.modify (· ++ [exact.project.database_path])
    pure (.ok ())
  let next : IO (RuntimeEndpoint.Reply Unit) := do
    log.modify (· ++ ["existing launcher step"])
    pure (.ok ())
  let tryStart := fun r => afterStart (start_project installedFixture admitted admitted.registry owner "trace" r) next
  let .error (.invalid_input _) ← tryStart { request with database := { boot.database with storageId := "foreign" } }
    | throw (IO.userError "Foreign storage admitted")
  let .error (.invalid_input _) ← tryStart { request with scope := { scope with instanceId := "foreign" } }
    | throw (IO.userError "Foreign instance admitted")
  let .error (.invalid_input _) ← tryStart { request with bootstrap_model_sha256 := "authored-model" }
    | throw (IO.userError "Foreign Model admitted")
  let .error (.invalid_input _) ← afterStart (start_project installedFixture admitted {} owner "trace" request) next
    | throw (IO.userError "Unowned serving scope admitted")
  unless (← log.get).isEmpty do throw (IO.userError "Admission failure ran work")
  let .ok () ← tryStart request | throw (IO.userError "Expected ordinary successful return")
  unless (← log.get) == [admitted.project.database_path, "existing launcher step"] do
    throw (IO.userError "Startup must precede the next existing operation")
  log.set []
  let unknown : CanonicalStart.StartOperation := fun _ => do
    log.modify (· ++ ["one dispatch"])
    pure (.error (.internal_error (.loader_start_outcome_unknown scope) "trace"))
  let .error (.internal_error (.loader_start_outcome_unknown observed) "trace") ←
    afterStart (start_project installedFixture admitted admitted.registry unknown "trace" request) next
    | throw (IO.userError "Unknown settlement was not passed through")
  unless observed == scope && (← log.get) == ["one dispatch"] do
    throw (IO.userError "Failed startup continued or retried")
