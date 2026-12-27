import DraftC201AtomicForeground
import ReleaseToolStartup

namespace Anechoic.Programmatic.AtomicForegroundReview

open RuntimeProjectAdmission (ConfiguredProject)
open Endpoint.ReleaseToolStartup

structure AtomicReadyBinding where
  private mk ::
  foreground : CommittedForeground
  tools : VerifiedTools

/-- Only the selected Project can use the atomic publication. The existing
    C214, C218 and C221 owner checks still run before returning their binding. -/
def bindAtomicTools (project : ConfiguredProject) (controlRoot : String) (observed : CommittedForeground)
    (structureResult : Option StructureSettlement)
    (verifyLifecycle : StructureSettlement → Option LifecycleVerification)
    (openQuery : Unit → Option OwnerReadOpening) : Option AtomicReadyBinding := do
  if observed.database_commit.connection.database.path != project.database_path ||
      observed.publication.publication != observed.database_commit.commit_id ||
      observed.publication.model != observed.projection.model || observed.projection.artifact.isEmpty then none
  else
    let tools ← bindTools ⟨project, controlRoot, observed.publication⟩ observed.state structureResult verifyLifecycle openQuery
    some ⟨observed, tools⟩

end Anechoic.Programmatic.AtomicForegroundReview
