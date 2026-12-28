import DraftC201DatabaseStartupEvidence

namespace Anechoic.Programmatic.DatabaseStartupReview

inductive StartupModelDisposition where
  | noApplicableConfig
  | checkedModel (model artifact : String)

/-- The owner reports absence or a checked build for the same projected inputs.
    A missing or failed read/build is not `noApplicableConfig`. -/
structure StartupModelOutcome where
  source : ForegroundSelection
  disposition : StartupModelDisposition

inductive StartupProjectionStep where
  | retainCanonical (source : ForegroundSelection)
  | reprojectRetained (target : ForegroundSelection)
  deriving BEq

/-- The Canonical foreground is intermediate. Only a changed Model selects
    reprojection, with the original STG attempt and generation unchanged. -/
def projectionAfterStartupModel (canonical : ForegroundSelection) (signal : StartupSignal)
    (foreground : Option ObservedForeground) (model : StartupModelOutcome) : Option StartupProjectionStep :=
  if assess canonical signal foreground != .foregroundVerified || model.source != canonical then none
  else match model.disposition with
  | .noApplicableConfig => some (.retainCanonical canonical)
  | .checkedModel modelPin artifact =>
    if modelPin.trimAscii.isEmpty || artifact.trimAscii.isEmpty then none
    else if modelPin == canonical.model then some (.retainCanonical canonical)
    else if artifact == canonical.artifact then none
    else some (.reprojectRetained { canonical with model := modelPin, artifact := artifact })

end Anechoic.Programmatic.DatabaseStartupReview
