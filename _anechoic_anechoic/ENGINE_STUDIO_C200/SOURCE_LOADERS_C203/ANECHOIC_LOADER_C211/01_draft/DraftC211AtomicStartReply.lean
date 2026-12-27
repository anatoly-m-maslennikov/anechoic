import DraftC211AtomicStagePlan
import SourceLoaderWire

namespace Anechoic.AnechoicLoad.AtomicReview

open Anechoic.Foreground
open Anechoic.Programmatic (StagingReceipt)
open Anechoic.Programmatic.SourceLoaderWire

private def startReceipt (settled : AtomicLoadReceipt) : StartReceipt :=
  let batch := settled.batch
  let staged : StagingReceipt := ⟨settled.scope, .anechoic, batch.watcher, settled.generation,
    batch.previousGeneration, batch.coveredPaths, batch.observedEffects, settled.issue_paths,
    batch.phase, batch.basis, batch.coveredSince, batch.coveredThrough⟩
  ⟨batch, ⟨staged, "anechoic_loader.stg_ops_ingestion_issues_atoms"⟩,
    ⟨settled.model, settled.artifact⟩, settled.commit⟩

def relayAtomicStart (registration : Option RegistrationReceipt)
    (settled : PipelineReply AtomicLoadReceipt) : StartReply :=
  ⟨registration, settled.and_then fun receipt => PipelineReply.ok (startReceipt receipt)⟩

end Anechoic.AnechoicLoad.AtomicReview
