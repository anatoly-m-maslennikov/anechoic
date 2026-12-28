import DraftC201FinalStartupProjection
import DraftC201MarkerRead

namespace Anechoic.Programmatic.DatabaseStartupReview

open Lean (Json)
open Anechoic.LocalDatabase

private def columns : List String := ["projection_job", "foreground_attempt_id", "model_sha256", "artifact_sha256"]

/-- Observe the one C217 outcome for the independently issued job. Compare
    its attempt separately, rather than filtering a mismatched result away.
    Use the same selected database connection as the Canonical marker read. -/
def reprojectionRead (database : DatabasePath) (reader : Connection .ro)
    (expected : ForegroundSelection) (job : String) : Except String ReadRequest := do
  let _ ← markerRead database reader expected
  if job.trimAscii.isEmpty then throw "Expected the issued startup projection job"
  return ⟨reader, ⟨"SELECT " ++ String.intercalate ", " columns ++
    " FROM atom_processor.ops_startup_reprojection WHERE projection_job=?", [Json.str job]⟩⟩

def decodeReprojection (canonical : ObservedForeground) (result : QueryRows) :
    Except String (Option ReprojectionOutcome) :=
  if result.columns.map (·.name) != columns then .error "Unexpected startup reprojection columns"
  else match result.rows with
    | [] => .ok none
    | [[.str job, .str attempt, .str model, .str artifact]] =>
      if attempt != canonical.selection.attempt then .error "Startup reprojection names a different foreground"
      else .ok (some ⟨job, job ++ "/atoms", canonical.selection, { canonical.selection with model := model, artifact := artifact }⟩)
    | _ => .error "Expected one exact startup reprojection row"

end Anechoic.Programmatic.DatabaseStartupReview
