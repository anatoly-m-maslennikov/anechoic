---
atom_family: SPEC
atom_id: AN-S-5352
container:
  component: C211
tier: 2
context:
  template: declared_package
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5352@5
  - AN-S-5352@6
state:
  status: ready
  version: 7
  updated_at: '2026-12-30T16:01:48+00:00'
---
## Summary

load_anechoic

## Purpose

EP23 stages one watcher-captured ANECHOIC batch to its admitted Project DB.
It does not scan or reopen files, interpret Atom schemas, or call C217.
The implementation loader is out of scope.

Accept one final observation per normalized relative path. Compare path
components, not string prefixes. Never follow a symlink outside the admitted
root. A lost subtree retires its descendants unless a newer verified
observation establishes replacement content. A superseded capture is
discarded before dispatch and has no STG effect.

Require UTF-8 and `---` on the first line. Decode the nonblank, unambiguous
YAML mapping up to the closing `---` as JSON; reject duplicate keys.
Store the complete following Markdown unchanged. An empty or
ASCII-whitespace-only body is missing. Do not require or deduplicate headings.

Retire current rows for removed paths. For malformed, unreadable, or
unavailable paths, retire affected rows (all descendants for a subtree) and
record one issue for that path. A file that vanishes after a create/change
observation is `CARRIER_VANISHED`, not a batch error; a confirmed remove
retires without an issue. Continue the batch. Preserve retired history.

Commit staged rows, retirements, issues, and the checkpoint delta together
against the exact binding and predecessor. Return the confirmed STG
generation and commit; do not attest INT or MRT readiness. Never replay an
unknown commit or advance the checkpoint on unconfirmed settlement. Apply typed upserts or
removals against the prior generation, including affected file and ancestor
hash rows, before stamping the root checkpoint. A lost root has no reusable
checkpoint. A mismatched or absent receipt after possible dispatch is
unknown, never a confirmed abort.

Emit batch begin and confirmed commit to stdout: Project, registration,
attempt, phase, predecessor and counts; commit adds generation and commit ID.
Emit a typed diagnostic to stderr for each path issue or failed batch; include
the same correlation, disposition and affected path or subtree if known. Log
no carrier body, credentials, or raw exception text. Use fixed sanitized
messages keyed by diagnostic code, and distinguish an observed issue from
an issue committed with a generation. EP23 owns
staging diagnostics; EP38 owns capture and watcher state transitions.

## Formal Identity

```lean
import C211
import C211ProjectionHandoff
import C211PathCheckpoint
import C211RawCarrierContract

open FormalSpec Anechoic.LocalDatabase
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic (WatcherAdmission)
open Anechoic.Foreground Anechoic.AnechoicLoad Anechoic.AnechoicLoad.AtomicReview

def endpoint_identity : EndpointIdentity := ⟨.anechoicLoader, "load_anechoic", some .background⟩
def endpoint_id : String := "EP23"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access where
  imports := [.db_adapter .rw]
  db.rw := ["anechoic_loader.stg_atoms", "anechoic_loader.stg_ops_load_attempts",
    "anechoic_loader.stg_ops_ingestion_issues_atoms", "anechoic_loader.stg_watch_checkpoint"]
```

## Formal Contract

```lean
def load_anechoic : FormalSpec.Api.ApcContract access where
  input := .call "load_anechoic" C211CarrierFormat.Batch
  output := PipelineReply C211CarrierFormat.StageReceipt
  typed_errors := PipelineReply.typed_errors C211CarrierFormat.StageReceipt
  side_effects := .from_access (.db .rw)
  caller := .only []
```

## Formal Solution

Each capture carries its normalized path once. Derive ordering, storage
effects and checkpoint changes from that capture; reject malformed event
order before dispatch. The trusted renderer joins relative components to the
admitted root, not to a path in the batch. Recompute ancestor digests from the
resulting checkpoint rows. A file replacing a directory clears old descendants;
a proven descendant clears any obsolete ancestor file. Keep closures from
superseded file captures but not their payloads. The writer closes old
intervals first, then inserts surviving replacements and commits the
checkpoint with a predecessor check in the same STG transaction.

```lean
open C211CarrierFormat
open Anechoic.Programmatic.C211ProjectionHandoff (StageRequest NativeOutcome verifyStage)
open Anechoic.Programmatic.C211PathCheckpoint (Basis Path Snapshot ChildDigest CheckpointDelta deriveDelta)

@[endpoint]
def load_anechoic
    (yamlToJson : String → Except Diagnostic Lean.Json)
    (issued : StageRequest) (basis : Basis) (generation : Option Nat)
    (readCheckpoint : Snapshot) (render : Path → String)
    (fileHash : ByteArray → String) (folderHash : List ChildDigest → String)
    (commitStaging : StageRequest → List StagingEffect → CheckpointDelta → PipelineReply StageReceipt)
    (readRetained : StageRequest → Option StageReceipt)
    (readNative : StageRequest → NativeOutcome StageRequest StageReceipt)
    (batch : Batch) : PipelineReply StageReceipt :=
  if !preflight issued generation batch then
    .failure (.invalid_input "Invalid STG issuance or capture order")
  else
    let planned := (resolve batch.captured).map (prepareCapture render fileHash yamlToJson issued.attempt)
    let delta := deriveDelta folderHash basis generation readCheckpoint (planned.map PlannedCapture.checkpoint)
    let response := commitStaging issued (planned.flatMap PlannedCapture.effects) delta
    let reply := match response.result with
      | .ok receipt => .confirmed receipt
      | .error _ => if response.is_unknown then .unknown else .knownNoCommit
    match verifyStage issued (readRetained issued) (readNative issued) reply with
    | .confirmed _ | .knownNoCommit => response
    | .unknown => .failure (.internal_error
        (.database (.database (.commit_outcome_unknown issued.transaction))) issued.attempt)
```
