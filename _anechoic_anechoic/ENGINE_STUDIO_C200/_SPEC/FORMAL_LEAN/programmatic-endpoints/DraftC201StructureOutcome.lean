import DraftC201FinalStartupProjection

namespace Anechoic.Programmatic.DatabaseStartupReview

/-- These inputs are selected before C214 runs, not learned from its reply. -/
structure StructureSelection where
  projection : FinalStartupProjection
  attempt : String

/-- One read of C214's existing attempt and published project singleton. -/
structure ObservedStructure where
  instanceId : String
  attempt : String
  status : String
  inputForeground : ForegroundSelection
  inputProjection : ForegroundSelection
  inputPublication : String
  consumedIdentityBasis : String
  publishedIdentityBasis : String
  publishedModel : String
  structureBasis : String

/-- Foreground evidence and the C214 publication must both match before an
    owner may bind the tools. This is not a credential or a Ready result. -/
def structureBasisForStartup (selected : StructureSelection)
    (structureRow : Option ObservedStructure) : Option String := do
  let row ← structureRow
  let final := selected.projection
  if row.status == "committed" && !selected.attempt.trimAscii.isEmpty && row.attempt == selected.attempt &&
      row.instanceId == final.effective.scope.instance_id && row.inputForeground == final.canonical &&
      row.inputProjection == final.effective && row.inputPublication == final.publication &&
      row.publishedModel == final.effective.model &&
      row.consumedIdentityBasis == row.publishedIdentityBasis &&
      !row.consumedIdentityBasis.trimAscii.isEmpty && !row.structureBasis.trimAscii.isEmpty then
    some row.structureBasis
  else none

end Anechoic.Programmatic.DatabaseStartupReview
