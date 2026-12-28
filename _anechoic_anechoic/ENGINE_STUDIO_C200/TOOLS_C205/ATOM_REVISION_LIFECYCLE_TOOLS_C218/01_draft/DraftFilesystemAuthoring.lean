import AtomLifecycleContract
import AtomLifecycleSolution

namespace AtomLifecycle.Solution.DraftFilesystem

open Anechoic.Model Anechoic.Programmatic.Endpoint

structure FileSource where
  path : String
  carrier : String
  revision : AtomPolicy.Revision
  deriving DecidableEq

structure FilePopulation where
  source : FileSource
  revisions : List AtomPolicy.Revision
  deriving DecidableEq

structure OneCreate where
  destination : AuthoringPlan
  files : FilePopulation

private def row (revision : AtomRevision) : AtomPolicy.Revision :=
  ⟨⟨revision.atom_id, revision.version⟩, .atom revision.family, revision.status⟩

def admitsDerivedDraft (mode : AuthoringMode) (plan : OneCreate) : Bool :=
  let source := plan.files.source.revision
  let population := plan.files.revisions
  let created := row plan.destination.revision
  let validSource := fun selector => AtomPolicy.selectAuthoringSource selector population == some source
  !plan.files.source.path.isEmpty && !plan.files.source.carrier.isEmpty &&
    !plan.destination.path.isEmpty && plan.destination.path != plan.files.source.path &&
    source.kind == created.kind && created.status == "draft" &&
    AtomPolicy.validAtomRevisionRef s!"{created.ref.atomId}@{created.ref.version}" &&
    (match mode with
     | .revise selector => validSource selector && created.ref.atomId == source.ref.atomId &&
       AtomPolicy.allocateRevision source.ref.atomId population == some created.ref.version
     | .copy selector => validSource selector && created.ref.version == 1 &&
       !(population.any fun prior => prior.ref.atomId == created.ref.atomId)
     | _ => false)

def ownerRecheck (plan : OneCreate) (currentFiles : Option FilePopulation)
    (destinationAbsent : Bool) : Bool :=
  currentFiles == some plan.files && destinationAbsent

structure DerivedPorts (Request : Type) where
  /-- Read the exact source and relevant revision population from the selected
  Project filesystem, in deterministic order. The Model and Structure are
  separate inputs; the Atom projection does not supply this population. -/
  readFiles : Request → AuthoringBasis → Except (PreflightFailure create_spec) FilePopulation
  plan : Request → AuthoringBasis → FilePopulation → CompiledEntity →
    Except (PreflightFailure create_spec) AuthoringPlan
  /-- Validate the entire single-create plan. Refuse if the Model requires any
  additional effects. -/
  validatePopulationAndPlacement : OneCreate → CompiledEntity →
    Except (PreflightFailure create_spec) Unit
  /-- Recheck the relevant Model and placement and apply the predicate to fresh
  filesystem evidence while holding the writer guard; create and read back
  exactly one file. -/
  guardedCreate : OneCreate → (Option FilePopulation → Bool → Bool) →
    Except (FailureReply create_spec) SavedSource

def solutionType (contract : FormalSpec.Api.ApcContract AtomLifecycle.Contract.access) : Type :=
  AuthoringPorts contract.input.parameters → DerivedPorts contract.input.parameters →
    contract.input.parameters → contract.output

private def matchesSelected (files : FilePopulation) (selected : AuthoringEditBasis) : Bool :=
  files.source.revision.ref == ⟨selected.revision.atom_id, selected.revision.version⟩ &&
    files.source.revision.status == selected.revision.status &&
    files.source.revision.kind == .atom selected.revision.family

def deriveAndSave {Request : Type} (ports : DerivedPorts Request) (request : Request)
    (basis : AuthoringBasis) (schema : CompiledEntity) : Except (FailureReply create_spec) (AuthoringPlan × SavedSource) := do
  let files ← (ports.readFiles request basis).mapError Subtype.val
  unless basis.selected.any (matchesSelected files) do throw invalid_authoring_basis
  let destination ← (ports.plan request basis files schema).mapError Subtype.val
  let operation : OneCreate := ⟨destination, files⟩
  unless matches_authoring_entity schema destination.revision &&
      admits_authoring_destination basis.mode basis.selected destination.revision &&
      admitsDerivedDraft basis.mode operation do
    throw (invalid_model "The selected operation does not admit this single-create plan.")
  (ports.validatePopulationAndPlacement operation schema).mapError Subtype.val
  let saved ← ports.guardedCreate operation (ownerRecheck operation)
  pure (destination, saved)

end AtomLifecycle.Solution.DraftFilesystem
