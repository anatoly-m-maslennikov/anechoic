import DraftC213StartupConfig
import DraftC201StartupModelProjection
import DraftC201MarkerRead
import Lean.Data.Json.Parser

namespace Anechoic.Programmatic.DatabaseStartupReview

open Anechoic.LocalDatabase
open Anechoic.Programmatic.StartupConfigReview (Selection readStartupConfig)

/-- Before skipping the build, observe the owner-defined selection through
    the existing admitted reader. No new Model attempt is needed. -/
def startupConfigRead (database : DatabasePath) (reader : Connection .ro)
    (source : ForegroundSelection) (layout : String) : Except String ReadRequest := do
  let _ ← markerRead database reader source
  if layout.trimAscii.isEmpty then throw "Expected the checked Canonical projection layout"
  let scope := source.scope
  let selected : Selection := ⟨⟨scope.project, scope.runtime, scope.instance_id⟩, source.attempt, source.generation,
    source.startup, scope.database, scope.storage, scope.server, source.model, source.artifact⟩
  return ⟨reader, readStartupConfig selected layout⟩

def decodeEmptyStartupConfig (source : ForegroundSelection) (result : QueryRows) : Except String StartupModelOutcome := do
  if result.columns.map (·.name) != ["roster", "templates"] then throw "Unexpected Project Config columns"
  let [[.str roster, .str templates]] := result.rows | throw "Expected one checked Project Config snapshot"
  let .arr rows ← Lean.Json.parse roster | throw "Invalid Project Config roster"
  unless rows.isEmpty && !templates.trimAscii.isEmpty do throw "Cannot skip an applicable Project Model build"
  pure ⟨source, .noApplicableConfig⟩

end Anechoic.Programmatic.DatabaseStartupReview
