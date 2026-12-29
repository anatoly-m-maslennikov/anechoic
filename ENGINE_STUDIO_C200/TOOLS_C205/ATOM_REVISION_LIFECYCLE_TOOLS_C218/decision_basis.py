"""Check carriers with the host-selected Model and trusted C217 validator source."""

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from ...LIBRARIES.carrier_read__shared import carrier_json_parts

_SOURCE = (
    Path(__file__).resolve().parents[2]
    / "PROCESSORS_C204/ATOM_AND_RELATION_PROJECTION_C217"
)
_CHECK = """import BootstrapCarrierValidation

open Lean Anechoic.Model Anechoic.C217.Bootstrap

structure Check where
  carrier : Carrier
  owner : String
  root : Bool
  deriving FromJson

def check (item : Check) : Except String Result := do
  if item.root then
    let [result] ← validateBatch item.owner (some item.carrier.path) [item.carrier] |
      throw "Expected only the admitted Project Declaration"
    pure result
  else
    validateOwnedCandidate item.carrier item.owner []

structure SpecRevision where
  id : String
  version : Nat
  status : String
  summary : Option String := none
  deriving FromJson

def SpecRevision.toModel (r : SpecRevision) : AtomRevision := ⟨r.id, r.version, .spec, r.status⟩

structure Transition where
  source : SpecRevision
  target : String
  validateRevision : Bool
  archiveReplaced : Bool
  population : List SpecRevision
  links : List (String × Nat)
  archived : List (String × Nat)
  deriving FromJson

structure Request where
  carriers : List Check
  transition : Option Transition
  deriving FromJson

def checkMove (move : Transition) : Except String Unit := do
  let some edge := find_lifecycle_transition specification_atom_revision_lifecycle move.source.status move.target
    | throw "Not a Canonical Specification lifecycle edge"
  unless edge.archive_replaced_revisions == move.archiveReplaced &&
      transition_requires_revision_validation .spec edge == move.validateRevision do
    throw "Lifecycle planning flags differ from the Canonical Model"
  let population := move.population.map SpecRevision.toModel
  let source := move.source.toModel
  let archived ← replacement_archival_targets edge source move.links population
  unless decide archived.Nodup && decide move.archived.Nodup && archived.all move.archived.contains &&
      move.archived.all archived.contains do
    throw "Archive effects differ from the Canonical replacement population"
  let after := population.map fun item =>
    if exact_revision_ref item == exact_revision_ref source then { item with status := move.target }
    else if archived.contains (exact_revision_ref item) then { item with status := "archived" }
    else item
  unless decide (after.map exact_revision_ref).Nodup && decide (after.filterMap current_atom_identity_key).Nodup do
    throw "Canonical lifecycle result has ambiguous revisions or Current status"
  let summaries := after.zip (move.population.map (·.summary))
  let summary_check : Decidable (atom_summary_consistency.holds summaries) := by
    unfold atom_summary_consistency
    refine @List.instDecidablePairwise _ _ ?_ summaries
    intro left right
    obtain ⟨left, _ | leftSummary⟩ := left
    all_goals obtain ⟨right, _ | rightSummary⟩ := right
    all_goals dsimp
    all_goals infer_instance
  unless @decide _ summary_check do throw atom_summary_consistency.name

def main (args : List String) : IO Unit := do
  let [request, reply] := args | throw (IO.userError "Expected validation request and response")
  let input : Request ← IO.ofExcept (fromJson? (← IO.ofExcept (Json.parse (← IO.FS.readFile request))))
  let status := input.transition.map fun move => match checkMove move with
    | .ok () => Json.null
    | .error reason => toJson reason
  let results ← IO.ofExcept (input.carriers.mapM check)
  IO.FS.writeFile reply (Json.mkObj [("carriers", toJson results), ("status", status.getD Json.null)]).compress
"""


class DecisionBasis:
    def __init__(self, image):
        if image.effective_project_model is not False:
            raise ValueError("C218 requires the shipped Canonical Model only")
        self.image = image

    def verify(self):
        source = _SOURCE / "BootstrapCarrierValidation.lean"
        try:
            bootstrap = source.read_bytes()
        except OSError as error:
            raise RuntimeError(
                "The shipped carrier validator is unavailable"
            ) from error
        return self.image.verify(), bootstrap

    def validate(self, declarations, candidates, transition, verified):
        inputs = [
            _candidate(
                item.path, item.raw, item.parent, root=item.component == "C00"
            )
            for item in declarations
        ]
        inputs.extend(_candidate(*item) for item in candidates)
        report = self._run(
            {"carriers": inputs, "transition": transition}, verified[1]
        )
        if not isinstance(report, dict) or report.keys() != {
            "carriers",
            "status",
        }:
            raise RuntimeError("Malformed Canonical validation envelope")
        if report["status"] is not None:
            raise ValueError(
                f"Canonical lifecycle move refused: {report['status']}"
            )
        response = report["carriers"]
        if not isinstance(response, list) or len(response) != len(inputs):
            raise RuntimeError("Invalid Canonical validator result population")
        for item, verdict in zip(inputs, response, strict=True):
            if (
                not isinstance(verdict, dict)
                or verdict.get("source") != item["carrier"]
                or "issue" not in verdict
            ):
                raise RuntimeError("Uncorrelated Canonical validator reply")
            if verdict["issue"] is not None:
                raise ValueError(
                    f"{item['carrier']['path']} failed Canonical validation: {verdict['issue']}"
                )
            if verdict.get("component_id") != item["owner"]:
                raise RuntimeError(
                    "Canonical validator returned a foreign owner"
                )

    def _run(self, inputs, bootstrap):
        image = self.image
        with TemporaryDirectory(prefix="c218-canonical-") as scratch:
            root = Path(scratch)
            environment = {
                **os.environ,
                "LEAN_PATH": os.pathsep.join((scratch, str(image.package))),
            }
            request, reply = root / "request.json", root / "reply.json"
            request.write_text(json.dumps(inputs), encoding="utf-8")
            (root / "BootstrapCarrierValidation.lean").write_bytes(bootstrap)
            try:
                subprocess.run(
                    [
                        image.lean,
                        "-DwarningAsError=true",
                        "-o",
                        root / "BootstrapCarrierValidation.olean",
                        "BootstrapCarrierValidation.lean",
                    ],
                    cwd=root,
                    env=environment,
                    check=True,
                    capture_output=True,
                )
            except subprocess.CalledProcessError as error:
                raise RuntimeError(
                    "Canonical validator did not compile"
                ) from error
            launcher = root / "Check.lean"
            launcher.write_text(_CHECK, encoding="utf-8")
            try:
                subprocess.run(
                    [
                        image.lean,
                        "-DwarningAsError=true",
                        "--run",
                        launcher,
                        request,
                        reply,
                    ],
                    cwd=root,
                    env=environment,
                    check=True,
                    capture_output=True,
                )
            except subprocess.CalledProcessError as error:
                raise RuntimeError(
                    f"Canonical validation did not settle: {(error.stdout + error.stderr).decode(errors='replace')}"
                ) from error
            try:
                return json.loads(reply.read_bytes())
            except (OSError, ValueError) as error:
                raise RuntimeError(
                    "Malformed Canonical validator reply"
                ) from error


def _candidate(path, raw, owner, *, root=False):
    header, content = carrier_json_parts(raw, path)
    return {
        "carrier": {
            "path": str(path),
            "filename": path.name,
            "header": json.dumps(header),
            "content": json.dumps(content),
        },
        "owner": owner,
        "root": root,
    }
