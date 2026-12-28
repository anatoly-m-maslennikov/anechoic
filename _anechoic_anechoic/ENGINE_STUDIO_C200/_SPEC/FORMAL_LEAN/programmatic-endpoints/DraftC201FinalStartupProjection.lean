import DraftC201StartupModelProjection

namespace Anechoic.Programmatic.DatabaseStartupReview

/-- The changed branch requires a persisted owner outcome for the already
    issued projection job. These are observations, not effects of dispatch. -/
structure ReprojectionOutcome where
  job : String
  publication : String
  canonical : ForegroundSelection
  effective : ForegroundSelection

structure FinalStartupProjection where
  private mk ::
  canonical : ForegroundSelection
  effective : ForegroundSelection
  publication : String

def verifyFinalStartupProjection (canonical : ForegroundSelection) (signal : StartupSignal)
    (foreground : Option ObservedForeground) (model : StartupModelOutcome)
    (issuedJob : Option String) (observed : Option ReprojectionOutcome) : Option FinalStartupProjection := do
  let row ← foreground
  match ← projectionAfterStartupModel canonical signal foreground model with
  | .retainCanonical source =>
    if issuedJob.isNone && observed.isNone then some ⟨source, source, row.transaction⟩ else none
  | .reprojectRetained target =>
    let job ← issuedJob
    let committed ← observed
    if !job.trimAscii.isEmpty && committed.job == job && committed.canonical == canonical &&
        committed.effective == target && !committed.publication.trimAscii.isEmpty &&
        committed.publication != row.transaction then some ⟨canonical, target, committed.publication⟩ else none

end Anechoic.Programmatic.DatabaseStartupReview
