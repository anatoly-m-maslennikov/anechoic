import DraftC201StructureOutcome
import DraftC201MarkerRead
import Lean.Data.Json.Parser

namespace Anechoic.Programmatic.DatabaseStartupReview

open Lean (Json)
open Anechoic.LocalDatabase

private def columns : List String :=
  ["instance_id", "attempt_id", "status", "input_basis", "structure_basis", "model_basis", "identity_basis"]

def structureOutcomeRead (database : DatabasePath) (reader : Connection .ro)
    (selected : StructureSelection) : Except String ReadRequest := do
  let source := selected.projection.canonical
  let _ ← markerRead database reader source
  if selected.attempt.trimAscii.isEmpty then throw "Expected the issued Structure attempt"
  return ⟨reader, ⟨"SELECT a.instance_id,a.attempt_id,a.status,a.input_basis::VARCHAR AS input_basis," ++
    "p.basis AS structure_basis,p.model_basis,p.identity_basis FROM canon.ops_structure_attempts a " ++
    "LEFT JOIN canon.mrt_project p ON p.singleton WHERE a.instance_id=? AND a.attempt_id=? AND a.processor='structure'",
    [.str source.scope.instance_id, .str selected.attempt]⟩⟩

private def matchesProjection (final : FinalStartupProjection) (input : Json) : Bool :=
  [("foreground_attempt", final.canonical.attempt), ("generation", final.canonical.generation),
   ("canonical_model", final.canonical.model), ("canonical_artifact", final.canonical.artifact),
   ("model", final.effective.model), ("artifact", final.effective.artifact), ("publication", final.publication)].all
     fun (key, value) => (input.getObjVal? key).toOption == some (.str value)

/-- Check persisted proof before constructing the exact Structure observation.
    A committed row without a matching current singleton is not success. -/
def decodeStructureOutcome (selected : StructureSelection) (result : QueryRows) :
    Except String (Option ObservedStructure) := do
  if result.columns.map (·.name) != columns then throw "Unexpected Structure outcome columns"
  let final := selected.projection
  match result.rows with
  | [] => pure none
  | [[.str instanceId, .str attempt, .str "committed", .str basis,
      .str structurePin, .str model, .str identity]] =>
    let input ← Json.parse basis
    let .str consumed ← input.getObjVal? "identity_basis" | throw "Malformed Structure identity basis"
    unless matchesProjection final input do throw "Unmatched Structure input projection"
    let row : ObservedStructure := ⟨instanceId, attempt, "committed", final.canonical,
      final.effective, final.publication, consumed, identity, model, structurePin⟩
    unless (structureBasisForStartup selected (some row)).isSome do throw "Unmatched Structure publication"
    pure (some row)
  | [[_, _, .str "failed", _, _, _, _]] => throw "Startup Structure build failed"
  | [[_, _, .str "unknown", _, _, _, _]] => throw "Startup Structure settlement unknown"
  | _ => throw "Expected one complete Structure outcome"

end Anechoic.Programmatic.DatabaseStartupReview
