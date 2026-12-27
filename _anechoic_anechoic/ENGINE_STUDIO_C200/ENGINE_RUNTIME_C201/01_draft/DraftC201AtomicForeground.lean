import SourceLoaderWire

namespace Anechoic.Programmatic.AtomicForegroundReview

open Anechoic.Foreground Endpoint SourceLoaderWire
open Anechoic.LocalDatabase (Connection CommitReceipt)

private def settleAtomicStaging (registered : RuntimeState) (assigned : LoaderIssueTable)
    (binding : ProjectBinding) (receipt : StartReceipt) : Option RuntimeState := do
  let watcher ← registered.watcher
  let staged := receipt.committed.receipt
  if registered.stage != .anechoicRunning || registered.anechoicPin != staged.previousGeneration ||
      registered.foregroundPin.isSome || watcher.scope != binding.scope || watcher.id != binding.watcher_id ||
      watcher.anechoicRoots != binding.anechoic_roots || assigned.scope != binding.scope ||
      assigned.table.role != loaderIssueRole .anechoic || assigned.table.id.isEmpty ||
      assigned.table.id != receipt.committed.parseIssueTable ||
      !staged.parseIssues.all binding.coversPath || staged.parseIssues.eraseDups.length != staged.parseIssues.length then none
  else some { registered with anechoicPin := some staged.generation, foregroundPin := some staged.generation }

structure CommittedForeground where
  private mk ::
  state : RuntimeState
  publication : ForegroundReceipt
  database_commit : CommitReceipt
  projection : ProjectionIdentity

/-- Consume only the exact native commit relayed by EP38. `publisher`
    identifies the output owner C217, not a second database writer. -/
def recordAtomicForeground (boot : BootInput) (registered : RuntimeState) (assigned : LoaderIssueTable)
    (binding : ProjectBinding) (writer : Connection .rw) (issuedProjection : ProjectionIdentity)
    (folder : String) (expected : StartExpectation) (response : StartReply) : Option CommittedForeground := do
  if registered.config != some boot || binding.scope != boot.scope || binding.manifest != boot.manifest ||
      binding.storage_id != boot.database.storageId || registered.startupWriter != some (startup_writer writer) ||
      expected.projection != issuedProjection || issuedProjection.model != registered.startupModel.getD boot.shippedModel then none
  else
    let committed ← accept_start_receipt folder expected binding writer response
    let staged ← settleAtomicStaging registered assigned binding committed
    let publication : ForegroundReceipt := ⟨boot.scope, .atomProjection, boot.frameworkVersion,
      issuedProjection.model, boot.manifest, committed.batch.generation, committed.database_commit.commit_id⟩
    let state ← commitForeground staged publication
    some ⟨state, publication, committed.database_commit, issuedProjection⟩

end Anechoic.Programmatic.AtomicForegroundReview
