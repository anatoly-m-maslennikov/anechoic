import AnechoicLoadSolution

namespace C211LoadCaseJson

open Lean Anechoic.AnechoicLoad Anechoic.LocalDatabase
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

private def effectJson : ChangeEffect → Json
  | .created path => Json.mkObj [("operation", .str "create"), ("path", .str path)]
  | .changed path => Json.mkObj [("operation", .str "edit"), ("path", .str path)]
  | .removed path => Json.mkObj [("operation", .str "remove"), ("path", .str path)]
  | .renamed previous path => Json.mkObj [("operation", .str "move"),
      ("previous_path", .str previous), ("path", .str path)]
private def carrierJson : CarrierCapture → Json
  | .parsed row => Json.mkObj [("kind", .str "parsed"), ("filename", .str row.filename),
      ("filepath", .str row.filepath), ("header", row.header), ("content", row.content)]
  | .malformed issue => Json.mkObj [("kind", .str "malformed"), ("filename", .str issue.filename),
      ("filepath", .str issue.filepath), ("code", .str issue.code), ("message", .str issue.message)]
  | .removed path => Json.mkObj [("kind", .str "removed"), ("filepath", .str path)]
private def capturedJson (item : CapturedChange) : Json :=
  Json.mkObj [("change", effectJson item.change), ("carrier", carrierJson item.carrier)]
def scopeJson (s : RuntimeScope) : Json :=
  Json.mkObj [("project", .str s.project), ("runtime", .str s.runtime), ("instance_id", .str s.instanceId)]
private def basisJson (b : FormalBasis) : Json := Json.mkObj [
  ("scope", scopeJson b.input.scope), ("formal_invocation_id", .str b.input.invocationId),
  ("anechoic_generation", .str b.input.anechoicGeneration),
  ("manifest_sha256", .str b.input.manifest),
  ("declared_hashes", Json.mkObj [
    ("model_manifests", .str b.input.hashes.modelManifests),
    ("templates", .str b.input.hashes.templates),
    ("component_identities", .str b.input.hashes.componentIdentities),
    ("architecture_declarations", .str b.input.hashes.architectureDeclarations)]),
  ("model_sha256", .str b.model), ("structure_sha256", .str b.structurePin),
  ("architecture_sha256", .str b.architecturePin)]
private def batchJson (b : LoaderBatch) : Json := Json.mkObj [
  ("scope", scopeJson b.scope), ("watcher_id", .str b.watcher), ("generation", .str b.generation),
  ("previous_generation", toJson b.previousGeneration), ("phase", .str (phaseTag b.phase)),
  ("covered_paths", toJson b.coveredPaths), ("basis", match b.basis with
    | none => .null
    | some basis => basisJson basis),
  ("covered_since", toJson b.coveredSince), ("covered_through", toJson b.coveredThrough),
  ("observed_changes", toJson (b.observedEffects.map effectJson))]
def statementJson (s : SqlStatement) : Json :=
  Json.mkObj [("sql", .str s.sql), ("params", toJson s.parameters)]
def requestJson (r : LoadRequest) : Json :=
  Json.mkObj [("attempt_id", .str r.attempt_id), ("batch", batchJson r.batch)]
def captureJson (c : Capture) : Json :=
  Json.mkObj [("changes", toJson (c.changes.map capturedJson)), ("enumerated_roots", toJson c.enumerated_roots)]

end C211LoadCaseJson
