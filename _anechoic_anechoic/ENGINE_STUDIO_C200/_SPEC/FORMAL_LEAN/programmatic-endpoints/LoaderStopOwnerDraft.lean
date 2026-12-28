import LoaderWire

namespace Anechoic.Programmatic.SourceLoaderWire

open FormalSpec

structure StopRequest where
  folder : String
  context : RemovalEvidence

structure RetainedRegistration (Watch : Type) where
  project : ProjectBinding
  attempt : String
  watcher : Watch
  settled : Bool
  removalStarted : Bool

def removalInvocationValid (request : RemovalEvidence) : Bool :=
  let invocation := request.invocation_id
  !invocation.isEmpty && invocation.trimAscii.toString == invocation &&
    !invocation.toList.any (fun c => c == '/' || c == '\\' || c == '\x00') &&
    invocation != request.registered_by

abbrev StopOwnerResult (Watch : Type) := Option (RetainedRegistration Watch) × StopReply

/-- One registry entry under the owner's existing serialization boundary.
    The observer port reports only whether this exact watcher was removed. -/
def stopOwner {Watch : Type} (request : StopRequest) (admitted : ProjectBinding)
    (retained : Option (RetainedRegistration Watch))
    (removeWatcher : Watch → IO Bool) (trace : String) : IO (StopOwnerResult Watch) := do
  let invalid := Except.error (.invalid_input "Invalid loader call")
  if request.folder != admitted.anechoic_folder || request.context.project != admitted then
    return (retained, invalid)
  let some registration := retained | return (retained, invalid)
  if registration.project != admitted || request.context.registered_by != registration.attempt ||
      !removalInvocationValid request.context then
    return (retained, invalid)
  let unknown := Except.error (.internal_error (.stop_outcome_unknown admitted.scope) trace)
  if !registration.settled || registration.removalStarted then
    return (retained, unknown)
  let pending := some { registration with removalStarted := true }
  if ← removeWatcher registration.watcher then
    return (none, .ok ⟨request.context⟩)
  else
    return (pending, unknown)

def stop_loaders_solution_type {access : FormalSpec.Api.Access}
    (contract : RuntimeEndpoint.Contract access) :=
  ∀ {Watch : Type}, contract.input.parameters → ProjectBinding →
    Option (RetainedRegistration Watch) → (Watch → IO Bool) → String →
    IO (Option (RetainedRegistration Watch) × contract.output)

end Anechoic.Programmatic.SourceLoaderWire
