import DraftC201ModelOutcomeRead
import DraftC201ReprojectionRead
import DraftC201StartupConfigRead

namespace Anechoic.Programmatic.DatabaseStartupReview

open Anechoic.LocalDatabase

inductive ModelReadSelection where
  | checkEmptyConfig (canonicalLayout : String)
  | issued (attempt checkedArtifact : String)

/-- Runtime supplies independent dispatch pins. The read port represents
    the existing C209 operation, not another owner request or a wire reply. -/
structure StartupProjectionRead where
  model : Option ModelReadSelection
  reprojectionJob : Option String
  read : ReadRequest → Except String QueryRows

private def requirePresent (value : Option α) : OptionT (Except String) α := .ok value

/-- Observe in dependency order on one tick. Missing evidence stops this
    observation, not the startup; bad evidence is terminal. No dispatch. -/
def readStartupProjection (database : DatabasePath) (reader : Connection .ro)
    (source : ForegroundSelection) (ports : StartupProjectionRead) : OptionT (Except String) FinalStartupProjection := do
  let markerCall ← OptionT.lift (markerRead database reader source)
  let rows ← OptionT.lift (ports.read markerCall)
  let marker ← OptionT.lift (decodeMarker source.attempt rows) >>= requirePresent
  unless assess source .observing (some marker) == .foregroundVerified do
    OptionT.lift (.error "Unmatched startup foreground")
  let selected ← requirePresent ports.model
  let model ← match selected with
    | .checkEmptyConfig layout => do
      let call ← OptionT.lift (startupConfigRead database reader source layout)
      let result ← OptionT.lift (ports.read call)
      OptionT.lift (decodeEmptyStartupConfig source result)
    | .issued attempt artifact => do
      let call ← OptionT.lift (modelOutcomeRead database reader source attempt)
      let result ← OptionT.lift (ports.read call)
      OptionT.lift (decodeModelOutcome source attempt artifact result) >>= requirePresent
  let some next := projectionAfterStartupModel source .observing (some marker) model
    | OptionT.lift (.error "Unmatched startup Model decision")
  let refreshed ← match next with
    | .retainCanonical _ => pure none
    | .reprojectRetained _ => do
      let job ← requirePresent ports.reprojectionJob
      let call ← OptionT.lift (reprojectionRead database reader source job)
      let result ← OptionT.lift (ports.read call)
      some <$> (OptionT.lift (decodeReprojection marker result) >>= requirePresent)
  match verifyFinalStartupProjection source .observing (some marker) model ports.reprojectionJob refreshed with
  | some final => pure final
  | none => OptionT.lift (.error "Unmatched startup reprojection")

end Anechoic.Programmatic.DatabaseStartupReview
