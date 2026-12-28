import DraftC201StartupModelProjection
import DraftC201MarkerRead
import Lean.Data.Json.Parser

namespace Anechoic.Programmatic.DatabaseStartupReview

open Lean (Json)
open Anechoic.LocalDatabase

private def columns := ["attempt_id", "status", "input_basis", "model", "artifact", "installed_model"]

def modelOutcomeRead (database : DatabasePath) (reader : Connection .ro)
    (source : ForegroundSelection) (issuedAttempt : String) : Except String ReadRequest := do
  let _ ← markerRead database reader source
  if issuedAttempt.trimAscii.isEmpty then throw "Expected the issued Model build attempt"
  return ⟨reader, ⟨"SELECT attempt_id,status,input_basis::VARCHAR AS input_basis,result_model_sha256 AS model," ++
    "result_artifact_sha256 AS artifact,(SELECT CASE WHEN count(*)=1 AND min(sha256(model::VARCHAR))=min(basis) " ++
    "THEN min(basis) END FROM canon.mrt_model) AS installed_model FROM canon.ops_model_attempts " ++
    "WHERE processor='model' AND instance_id=? AND attempt_id=?", [.str source.scope.instance_id, .str issuedAttempt]⟩⟩

private def matchesSource (source : ForegroundSelection) (input : String) : Bool :=
  (Json.parse input).toOption.any fun value =>
    [("foreground_attempt", source.attempt), ("generation", source.generation), ("canonical_model", source.model),
      ("canonical_artifact", source.artifact)].all fun (key, expected) =>
        (value.getObjVal? key).toOption == some (.str expected)

/-- Absence is pending, never no-config. The independently checked artifact
    must match the persisted result and the installed Model must agree. -/
def decodeModelOutcome (source : ForegroundSelection) (issuedAttempt checkedArtifact : String)
    (result : QueryRows) : Except String (Option StartupModelOutcome) :=
  if result.columns.map (·.name) != columns then .error "Unexpected Model outcome columns"
  else match result.rows with
    | [] => .ok none
    | [[.str attempt, .str "pending", .str input, .null, .null, _]] =>
      if attempt == issuedAttempt && matchesSource source input then .ok none
      else .error "Unmatched pending Model attempt"
    | [[.str attempt, .str "committed", .str input, .str model, .str artifact, .str installed]] =>
      if attempt == issuedAttempt && matchesSource source input && model == installed &&
          !model.trimAscii.isEmpty && !artifact.trimAscii.isEmpty && artifact == checkedArtifact &&
          ((model == source.model) == (artifact == source.artifact)) then
        .ok (some ⟨source, .checkedModel model artifact⟩)
      else .error "Unmatched committed Model outcome"
    | [[_, .str "failed", _, _, _, _]] => .error "Startup Model build failed"
    | [[_, .str "unknown", _, _, _, _]] => .error "Startup Model build settlement unknown"
    | _ => .error "Expected one complete Model outcome"

end Anechoic.Programmatic.DatabaseStartupReview
