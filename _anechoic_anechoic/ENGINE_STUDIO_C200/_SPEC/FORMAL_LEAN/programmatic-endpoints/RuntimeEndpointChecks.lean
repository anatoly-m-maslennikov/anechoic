import runtime_endpoint_solutions

open Anechoic.Programmatic
open Anechoic.Programmatic.RuntimeProjectAdmission (ConfiguredProject StartupInputs)
open Anechoic.Programmatic.RuntimeStop (OwnerObservation)
open Anechoic.Programmatic.SourceLoaderWire (ProjectBinding StartExpectation StopRequest StopReply)

private def admission_inputs : StartupInputs :=
  ⟨⟨["/project"]⟩, startupInput.settings, shipped, [⟨"/project", startupInput, ".anechoic", "AN", "/project/atoms.duckdb"⟩]⟩

private def live_registry : ServingRegistry := ⟨[runtimeScope]⟩

private def live_runtime : RuntimeState :=
  (run shipped startupInput {} bootstrapReady).getD {}

private def settled_runtime : RuntimeState :=
  { stage := .terminated, stoppedScope := some runtimeScope }

#guard
  let request : RuntimeProjectAdmission.Request := ⟨"/project", startupInput.manifest⟩
  let duplicate := { admission_inputs with projects := admission_inputs.projects ++ admission_inputs.projects }
  (match _root_.admit_project admission_inputs {} "trace" request with
   | .ok admitted => ownsServingProject admitted.registry runtimeScope
   | .error _ => false) &&
  (match _root_.admit_project admission_inputs {} "trace" { request with manifest_sha256 := "stale-manifest" } with
   | .error (.invalid_input _) => true
   | _ => false) &&
  (match _root_.admit_project duplicate {} "trace" request with
   | .error (.internal_error .invalid_settings_basis "trace") => true
   | _ => false)

#guard
  let other := { runtimeScope with instanceId := "other-instance" }
  match _root_.admit_project admission_inputs ⟨[other]⟩ "trace" ⟨"/project", startupInput.manifest⟩ with
  | .error (.internal_error (.conflicting_project_binding _) "trace") => true
  | _ => false

#guard match _root_.attach_shared_watcher live_registry live_runtime (.component (displayName .anechoicLoader)) "trace" ⟨runtimeScope, ["atoms"]⟩ with
  | .ok subscribed => subscribed == ⟨runtimeScope, "watcher", ["atoms"]⟩
  | _ => false

#guard match _root_.attach_shared_watcher live_registry live_runtime (.component (displayName .anechoicLoader)) "trace" ⟨runtimeScope, ["src"]⟩ with
  | .error (.invalid_input _) => true
  | _ => false

#guard match _root_.attach_shared_watcher live_registry
    { live_runtime with watcher := none } (.component (displayName .anechoicLoader)) "trace" ⟨runtimeScope, ["atoms"]⟩ with
  | .error (.internal_error .watcher_unavailable "trace") => true
  | _ => false

private def with_live_admission (check : RuntimeProjectAdmission.ProjectAdmission → Bool) : Bool :=
  (_root_.admit_project admission_inputs {} "trace" ⟨"/project", startupInput.manifest⟩).toOption.any check

private def issuedStart : StartExpectation :=
  let project : ProjectBinding := ⟨runtimeScope, "/project/.anechoic", startupInput.manifest,
    ⟨"/project/atoms.duckdb"⟩, startupInput.database.storageId, "server", "watcher",
    startupInput.anechoicRoots, some "/project/project.md"⟩
  ⟨project, "start-1", "generation", ⟨startupInput.shippedModel, "artifact"⟩⟩

private def registration : RuntimeProjectAdmission.RegistrationState :=
  .confirmed issuedStart ⟨issuedStart.project, issuedStart.attempt_id⟩

private def removeExact (request : StopRequest) : StopReply :=
  if request.folder == "/project/.anechoic" && request.context == ⟨issuedStart.project, "start-1", "stop-1"⟩ then
    .ok ⟨request.context⟩
  else .error (.invalid_input "Wrong removal request")

private def ownerDone (watcher : Option String := some "watcher") (scope : RuntimeScope) : OwnerObservation :=
  .stopped scope watcher settled_runtime

private def unknownStop : RuntimeEndpoint.Reply RuntimeStop.StoppedProject → Bool
  | .error (.internal_error (.stop_outcome_unknown scope) "trace") => scope == runtimeScope
  | _ => false

#guard with_live_admission fun admission =>
  let other := { runtimeScope with project := "other" }
  match _root_.stop_project admission ⟨[runtimeScope, other]⟩ live_runtime registration "stop-1" removeExact
    (ownerDone) "trace" runtimeScope with
  | .ok stopped => stopped.scope == runtimeScope && stopped.registry.scopes == [other]
  | _ => false

#guard with_live_admission fun admission =>
  let config := live_runtime.config.map fun boot => { boot with manifest := "reloaded-manifest" }
  match _root_.stop_project admission live_registry { live_runtime with config := config } registration "stop-1"
    removeExact (ownerDone) "trace" runtimeScope with
  | .ok stopped => stopped.registry.scopes.isEmpty
  | _ => false

#guard with_live_admission fun admission =>
  let unobserved := { live_runtime with watcher := none, foreground := none }
  let run := fun observed remove => _root_.stop_project admission live_registry unobserved observed
    "stop-1" remove (ownerDone none) "trace" runtimeScope
  (run registration removeExact).isOk &&
    (run .not_started (fun _ => .error (.invalid_input "Must not remove"))).isOk &&
    unknownStop (run .outcome_unknown (fun _ => .error (.invalid_input "Must not remove")))

#guard with_live_admission fun admission =>
  let run := fun remove stop => _root_.stop_project admission live_registry live_runtime registration "stop-1"
    remove stop "trace" runtimeScope
  unknownStop (run removeExact (ownerDone (some "other-watcher"))) &&
    unknownStop (run removeExact (fun _ => .unknown)) &&
    unknownStop (run (fun req => .ok ⟨{ req.context with invocation_id := "foreign" }⟩) (fun _ => .refused)) &&
    unknownStop (run (fun req => .ok ⟨{ req.context with registered_by := "other-start" }⟩) (fun _ => .refused)) &&
    unknownStop (run (fun req => .ok ⟨{ req.context with project :=
      { req.context.project with project_declaration := none } }⟩) (fun _ => .refused))

#guard with_live_admission fun admission =>
  let failure := fun _ => .error (.internal_error .stop_refused "loader-trace")
  match _root_.stop_project admission live_registry live_runtime registration "stop-1" failure
    (ownerDone) "trace" runtimeScope with
  | .error (.internal_error .stop_refused "loader-trace") => true
  | _ => false

#guard with_live_admission fun admission =>
  let run := fun invocation scope => _root_.stop_project admission live_registry live_runtime registration
    invocation removeExact (fun _ => .unknown) "trace" scope
  ([run "stop-1" { runtimeScope with instanceId := "foreign" }, run "start-1" runtimeScope]).all fun result =>
    match result with
    | .error (.invalid_input _) => true
    | _ => false

#guard with_live_admission fun admission =>
  let changed := { issuedStart.project with scope := { runtimeScope with instanceId := "foreign" } }
  let foreign : RuntimeProjectAdmission.RegistrationState := .confirmed issuedStart ⟨changed, "start-1"⟩
  unknownStop (_root_.stop_project admission live_registry live_runtime foreign "stop-1"
    (fun _ => .error (.invalid_input "Must not remove")) (ownerDone) "trace" runtimeScope)

#guard match _root_.attach_shared_watcher live_registry live_runtime (.component (displayName .apiBackend))
    "trace" ⟨runtimeScope, ["atoms"]⟩ with
  | .error (.invalid_input _) => true
  | _ => false

#guard
  let alias := { admission_inputs with
    settings := ⟨["/project", "/alternate"]⟩
    projects := admission_inputs.projects ++ [⟨"/alternate", startupInput, ".anechoic", "AN", "/project/atoms.duckdb"⟩] }
  match _root_.admit_project alias {} "trace" ⟨"/project", startupInput.manifest⟩ with
  | .error (.internal_error .invalid_settings_basis "trace") => true
  | _ => false
