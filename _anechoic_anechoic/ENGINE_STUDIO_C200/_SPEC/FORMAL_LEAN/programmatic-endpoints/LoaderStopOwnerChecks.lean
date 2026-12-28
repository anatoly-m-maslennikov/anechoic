import c211_stop_loaders

open Anechoic.Programmatic Anechoic.Programmatic.SourceLoaderWire

private def project : ProjectBinding :=
  ⟨⟨"project", "runtime", "instance"⟩, "/project/.anechoic", "manifest", ⟨"/project/atoms.duckdb"⟩,
    "storage", "server", "watcher", ["/project/.anechoic"], none⟩
private def request : StopRequest := ⟨project.anechoic_folder, ⟨project, "initial", "remove"⟩⟩
private def registration : RetainedRegistration Unit := ⟨project, "initial", (), true, false⟩

#eval show IO Unit from do
  let calls ← IO.mkRef 0
  let remove := fun _ : Unit => do calls.modify (· + 1); return true
  let (none, .ok removed) ← stop_loaders request project (some registration) remove "trace"
    | throw (IO.userError "Expected exactly one settled removal")
  unless removed.removed == request.context && (← calls.get) == 1 do
    throw (IO.userError "Stop did not correlate the exact removed registration")
  let (_, .error _) ← stop_loaders { request with folder := "/wrong" } project (some registration) remove "trace"
    | throw (IO.userError "Wrong folder did not refuse removal")
  let (some unsettled, .error _) ← stop_loaders request project (some registration) (fun _ => pure false) "trace"
    | throw (IO.userError "Unknown removal did not retain the registration")
  unless unsettled.removalStarted && (← calls.get) == 1 do
    throw (IO.userError "A refused or unknown removal reported an extra effect")
