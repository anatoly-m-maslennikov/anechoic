namespace Anechoic.Programmatic.DatabaseStartupReview

structure StartupScope where
  project : String
  runtime : String
  instance_id : String
  database : String
  storage : String
  server : String
  deriving BEq

structure ForegroundSelection where
  scope : StartupScope
  startup : String
  attempt : String
  generation : String
  model : String
  artifact : String
  deriving BEq

/-- The database marker is success-only. Exact coverage is a producer
    invariant, not a separate column or a transport outcome. -/
structure ObservedForeground where
  selection : ForegroundSelection
  transaction : String

inductive StartupSignal where
  | observing
  | refused
  | unknownExchange
  | stopped

structure CoverageSlot where
  attempt : String
  generation : String
  model : String
  artifact : String
  complete : Bool

/-- Candidate for the final write, not proof that it committed. Absence
    means refuse the batch; writing nothing and committing is not success. -/
def markerForBatch (issued : ForegroundSelection) (transaction : String)
    (coverage : List CoverageSlot) : Option ObservedForeground :=
  match coverage with
  | [row] =>
    if transaction == issued.attempt ++ "/stage" && row.attempt == issued.attempt &&
      row.generation == issued.generation && row.model == issued.model &&
      row.artifact == issued.artifact && row.complete then
      some ⟨issued, transaction⟩
    else none
  | _ => none

inductive Assessment where
  | pending
  | failed
  | unknown
  | stopped
  | uncorrelated
  | foregroundVerified
  deriving BEq

/-- Assess a pending startup. A correlated terminal refusal, unknown exchange,
    or stop ends observation even without a row. Success has no wire signal:
    the marker read from the selected DB proves only foreground completion. -/
def assess (expected : ForegroundSelection) (signal : StartupSignal)
    (observed : Option ObservedForeground) : Assessment :=
  match signal with
  | .refused => .failed
  | .unknownExchange => .unknown
  | .stopped => .stopped
  | .observing => match observed with
    | none => .pending
    | some row =>
      if row.selection != expected || row.transaction != expected.attempt ++ "/stage"
      then .uncorrelated else .foregroundVerified

/-- Read again on the existing tick only while the observation is pending.
    This function never dispatches or repeats an owner operation. -/
def observeOnNextTick : Assessment → Bool
  | .pending => true
  | _ => false

example (expected : ForegroundSelection) :
    assess expected .observing none = .pending ∧
    assess expected .refused none = .failed := ⟨rfl, rfl⟩

private def selected : ForegroundSelection :=
  ⟨⟨"project", "runtime", "instance", "database", "storage", "server"⟩,
    "startup", "attempt", "generation", "model", "artifact"⟩

#guard assess selected .observing (some ⟨selected, "attempt/stage"⟩) == .foregroundVerified
#guard assess selected .unknownExchange none == .unknown &&
  assess selected .stopped none == .stopped
#guard observeOnNextTick (assess selected .observing none) &&
  !observeOnNextTick .failed && !observeOnNextTick .unknown && !observeOnNextTick .stopped &&
  !observeOnNextTick .foregroundVerified && !observeOnNextTick .uncorrelated
#guard assess selected .observing
  (some ⟨{ selected with generation := "other" }, "attempt/stage"⟩) == .uncorrelated
#guard assess selected .observing
  (some ⟨selected, "attempt/start"⟩) == .uncorrelated

private def exactCoverage : CoverageSlot :=
  ⟨"attempt", "generation", "model", "artifact", true⟩

#guard assess selected .observing (markerForBatch selected "attempt/stage" [exactCoverage]) == .foregroundVerified
#guard (markerForBatch selected "attempt/stage" []).isNone
#guard (markerForBatch selected "attempt/stage" [exactCoverage, exactCoverage]).isNone
#guard (markerForBatch selected "attempt/stage" [{ exactCoverage with model := "other" }]).isNone
#guard (markerForBatch selected "attempt/stage" [{ exactCoverage with complete := false }]).isNone
#guard (markerForBatch selected "attempt/start" [exactCoverage]).isNone

end Anechoic.Programmatic.DatabaseStartupReview
