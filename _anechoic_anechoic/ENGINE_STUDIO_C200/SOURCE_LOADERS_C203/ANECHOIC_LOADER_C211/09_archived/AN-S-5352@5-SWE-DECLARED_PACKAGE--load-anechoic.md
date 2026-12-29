---
atom_family: SPEC
atom_id: AN-S-5352
container:
  component: C211
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: archived
  version: 5
  updated_at: '2026-12-28T16:31:25Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5352@4
  - AN-S-5352@3
---

## Summary

load_anechoic

## Purpose

Stage parsed ANECHOIC Atoms and record format failures. Preserve authored
header keys and top-level section names and bodies without interpreting them
against a Project Model. Normalize line endings and outer section newlines
without removing Markdown indentation or trailing spaces.

EP23 retains its authored identity for this C211-local loader operation.
Only the watcher inside the same C211 process invokes it, for the initial
load triggered by EP38 or for a subsequent admitted change. Do not register
an IPC route, expose a tool, or admit any cross-component or manual caller.
The watcher attaches the exact admitted Project binding to each work item;
the loader reads via C210 and stages through C209. Consumers read committed
data through C209, not through this operation or a file-event subscription.

C211's watcher may observe one separately admitted exact Project Declaration
file beside the control directory. It is not a directory root and never grants access to a
sibling or descendant. The complete foreground capture must contain that
admitted file and fail if it is missing, not a regular file, or changes during
capture. Observe the Project root non-recursively and filter root events by
that exact path. A rename out of the slot removes the old carrier; it never
admits the destination. A regular update at the slot is staged in the next
retained generation. C211 does not interpret the Declaration or validate the
parent chain. C217 must not publish a regular projection without a valid root.

For continuous intake, C211's watcher retains ordered raw observations and
projects the final effect per admitted path before invoking its loader.
Never mix bindings in a batch. A later
reported removal or move out of a path supersedes an earlier update at that
path within the same batch. Preserve both sides of a move when neither side
is superseded. C211 captures only the surviving inputs; it does not infer a
removal from a missing file or retry capture. Foreground enumeration is
unchanged.

Beta Local Release must handle the complete admitted live capture, including
individual carriers whose SQL parameters exceed the normal C202 frame bound.
Do not exclude large or non-fixture Atoms, publish partially retained source,
or lower the read-back requirement to fit a transport limit. Before dispatch,
measure complete encoded request bytes, not merely the carrier file sizes.
A bounded transfer design must preserve the exact ordered captured effects,
all authored bytes after specified normalization, and all ingestion issues.
If auxiliary transfers are needed, bind their exact membership and completion
to one attempt, the C211 writer, and the selected Project/Runtime/instance
and database. Transferred inputs are not a retained generation. Only one
confirmed final transaction may reconcile the predecessor, publish the
staged rows and issues, and mark the generation retained. Refuse an absent,
foreign, incomplete, or changed transfer without advancing retention. Unknown
transfer or final settlement must not be replayed or count as Ready.

Candidate transfer for review: use bounded byte ranges of the exact capture
encoded as ASCII hex, keeping each fully encoded request inside the existing
limit even at UTF-8 boundaries. Store only attempt-local input on the issued
C211 writer, invisible to staging readers. Pin the intended byte length,
ordered range count and full capture hash before the first transfer. The
final transaction guards exact unique range numbers, lengths and hash of
the reconstructed capture before decoding it. It may then run the existing
staging plan and dispose of the private input in that same transaction.
Check the exact receipt of every transfer before dispatching the next one.
The draft does not authorize auxiliary storage until its owner declaration,
scope, admission and failure handling are reviewed.

Before promotion of the transfer design, verify a full capture on this live
Project's real inventory and an oversized single carrier. Also verify refusal
of missing or foreign input without visible partial retention and success
only after one exact owner commit. This draft does not expand C202/C209
transport admission or declare auxiliary table authority.

An uncertain staging write produces no failed marker. If settlement of a
failure-marker write is itself unknown, retain the original error as primary,
report the overall outcome as unknown, and report only confirmed receipts. Do
not retry either write.

### Final load transition for atomic DuckDB projection (review)

Select the next generation number inside the staging transaction for the
exact `started` attempt and check its predecessor before changing staged rows.
Carry that number within the transaction; do not populate the persistent
attempt's generation fields while `started`, as required by the Active
ANECHOIC Load Attempts Table DDL. Use the same number to close validity intervals and insert
successor rows, then record ingestion issues. Execute C217's checked SQL
against that generation in the same C202 transaction. A separate final update
sets `done`, both generation fields and `retained` together only after the
projection succeeds. It does not fire a projection trigger. Return the one
exact native outcome; neither retry nor infer confirmation from `done` readback.

A successful staging commit alone does not verify this order. The current
`stage_transaction()` marks the attempt `done` before writing staged rows.
`DraftC211AtomicStagePlan.lean` in this Draft folder specifies the replacement
plan for the exact captured changes and a C217-checked program tied to the
admitted attempt, Project/database, generation, Model and artifact. Its
projection step follows the staging and issue writes and precedes `done`.
The emitted result query determines the exact attempt, generation, Model
and artifact with coverage evidence. The foreground final statement consumes
it via `DraftC211ForegroundCompletion.lean`. Continuous loads still use the
separate result query and `done` update. The settlement check requires the
same result columns at the position issued for that phase and correlates
that row to the single native commit. Missing settlement
and incomplete projection are terminal. Incomplete projection cannot yield a
successful Load receipt, but it does not erase an independently confirmed
native commit. The Formal EP23 entry below uses the resident registration's
recursive roots and separately admitted exact Project Declaration. It matches
the exact file without treating it as a directory, then captures and applies the
checked plan. `DraftC211AtomicStartReply.lean` lowers the EP23 observation
into the proposed `start_loaders` staging reply. A success carries its exact
Model, artifact and stage receipt. An error carries its primary code and
ordered additional codes. Both carry only the commits EP23 confirmed; the
packaged atomic path supplies neither wire warnings nor diagnostic traces.
The ANECHOIC Loader owns `start_loaders` and `stop_loaders` and supplies
registration evidence separately. This relay does not create a commit or
infer registration from staging settlement. Review this support together
with the Loader ownership transfer. The proposed `C211` module imports the
atomic stage plan and its exact Solution signature. The Declared Package
imports only `C211`; the Active owner module and verifier do not yet select
this Draft support.

For the database-reported startup contract, C211 writes one foreground
completion marker in the same transaction as staging and publication. Check
complete projection coverage for the exact attempt, generation, Model and
artifact inside that transaction, before writing the marker or setting `done`.
Missing, conflicting or incomplete coverage fails the transaction. No success
marker is visible unless that transaction commits. Use the issued transaction
ID (`<attempt>/stage`), not the opaque C202 commit ID generated after the write.
The marker identifies the admitted Project, Runtime instance, database and
storage, C202 server, startup, attempt, generation, Model and artifact. Write
it only for the initial foreground load, never for subsequent watcher batches.

For that initial load, use the C217 program's emitted result query as the
input to the final DuckDB statement. Materialize it once and require exactly
one row matching the independently issued `(attempt, generation, Model,
artifact)` with `coverage_ok IS TRUE`. Update exactly one matching
`started` row in `anechoic_loader.stg_ops_load_attempts`. Set `done`, the generation
fields, `retained` and the entire startup binding together. Return the same
five result columns (`attempt`, `generation`, `model`, `artifact`,
`coverage_ok`) at the issued result position, using the updated row. A
missing or mismatched coverage row, multiple rows, or no updated attempt
raises an error in this transaction; do not commit an empty final update.
Keep the existing temporary generation-pin cleanup inside the batch. Do
not add a persistent report table or change continuous-load completion.

Engine Runtime reads the committed marker through C209. The ordinary `done`
row, an earlier generation and the EP38 reply are not substitutes. Absence is
not proof of failure or abort; report a separately observed terminal error
without retry. Do not change EP23 local ownership or add a reporting or
publication write after the commit. The Draft Formal EP23 solution issues the
foreground guard and retains its local native result check. Keep this
revision Draft until the persisted shape, joint EP38 dispatch, exact C201
consumer and remaining owner outcomes are bound and checked together.

## Formal Identity

```lean
import C211

open FormalSpec Anechoic.LocalDatabase
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic (WatcherAdmission)
open Anechoic.Foreground Anechoic.AnechoicLoad Anechoic.AnechoicLoad.AtomicReview

def endpoint_identity : EndpointIdentity := ⟨.anechoicLoader, "load_anechoic", some .background⟩
def endpoint_id : String := "EP23"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := Anechoic.AnechoicLoad.access
```

## Formal Contract

```lean
def load_anechoic : FormalSpec.Api.ApcContract access where
  input := .call "load_anechoic" LoadRequest
  output := PipelineReply AtomicLoadReceipt
  typed_errors := PipelineReply.typed_errors AtomicLoadReceipt
  side_effects := .from_access (.db .rw)
  caller := .only []
```

## Formal Solution

```lean
private def markFailure (ports : LoadPorts) (database : ProjectDatabase) (request : LoadRequest)
    (trace : String) (failure : PipelineReply AtomicLoadReceipt) : PipelineReply AtomicLoadReceipt :=
  match failure.result with
  | .ok _ => failure
  | .error errors =>
    if failure.is_unknown then failure else
      let tx := request.attempt_id ++ "/failed"
      let marker := submit_transaction ports.commit database trace tx
        ⟨database.writer, tx, Anechoic.AnechoicLoad.StageSql.fail_attempt request.attempt_id, []⟩
      let extra := match marker.result with
        | .ok _ => []
        | .error other => other.to_list
      ⟨.error { errors with rest := errors.rest ++ extra }, failure.warnings ++ marker.warnings,
        failure.confirmed_effects ++ marker.confirmed_effects⟩

private def settleStage (ports : AtomicLoadPorts) (database : ProjectDatabase) (request : LoadRequest)
    (trace : String) (issued : IssuedLoad) : PipelineReply AtomicLoadReceipt :=
  let (invocation, observed) := ports.observe issued.transaction
  if invocation != issued.transaction.transaction_id then
    .failure (.internal_error (.database (.database (.commit_outcome_unknown issued.transaction.transaction_id))) trace)
  else match confirmCapture issued observed with
  | .ok receipt => ⟨.ok receipt, [], [receipt.commit]⟩
  | .error (.database fault) =>
    let error := match fault with
      | .invalid_input message => required_step_error trace (.invalid_input message)
      | .internal_error cause origin => .internal_error (.database cause) origin
    match observed with
    | .aborted .. => markFailure ports.loader database request trace (.failure error)
    | _ => .failure error
  | .error (.unmatched_settlement tx) =>
    .failure (.internal_error (.database (.database (.commit_outcome_unknown tx))) trace)
  | .error (.incomplete_projection _) =>
    let committed := ((classify_transaction issued.transaction observed).bind Except.toOption).toList
    ⟨.error ⟨.internal_error .projection_failed trace, []⟩, [], committed⟩

private def captureAndStage (ports : AtomicLoadPorts) (database : ProjectDatabase) (request : LoadRequest)
    (projection : CheckedProjectionBasis) (trace : String) : PipelineReply AtomicLoadReceipt :=
  let captured := capture_carriers ports.loader request trace
  match captured.result with
  | .error errors => markFailure ports.loader database request trace ⟨.error errors, captured.warnings, captured.confirmed_effects⟩
  | .ok _ => captured.and_then fun changes =>
    match issueCapture database request changes projection with
    | .ok issued => settleStage ports database request trace issued
    | .error detail => .failure (.internal_error (.projection_shape detail) trace)

@[endpoint]
def load_anechoic (database : ProjectDatabase) (watcher : AtomicWatcherAdmission) (ports : AtomicLoadPorts)
    (projection : CheckedProjectionBasis) (trace : String) (request : LoadRequest) : PipelineReply AtomicLoadReceipt :=
  if admitsAtomicLoad database watcher request && projection.matches database request then
    (record_started ports.loader database request trace).and_then fun _ =>
      captureAndStage ports database request projection trace
  else .failure (.invalid_input "Expected the admitted ANECHOIC batch and its C217 projection basis")
```
