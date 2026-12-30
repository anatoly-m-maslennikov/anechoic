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
namespace C211CarrierFormat

open Anechoic.Programmatic.C211ProjectionHandoff

structure Diagnostic where
  code : String
  message : String
  deriving DecidableEq, Repr

inductive Fault where
  | invalidUtf8 | invalidEnvelope | missingHeader | missingContent
  | invalidYaml (diagnostic : Diagnostic)
  deriving DecidableEq, Repr

structure Payload where
  header : Lean.Json
  content : String

private def delimiterLine (line : String) : Bool :=
  line == "---" || line == "---\r"

def envelope (source : String) : Except Fault (String × String) := do
  match source.splitOn "\n" with
  | opening :: rest =>
    unless delimiterLine opening do throw .invalidEnvelope
    let (header, tail) := rest.span (fun line => !delimiterLine line)
    match tail with
    | [] => throw .invalidEnvelope
    | _ :: content =>
      let yaml := String.intercalate "\n" header
      let markdown := String.intercalate "\n" content
      if yaml.trimAscii.isEmpty then throw .missingHeader
      if markdown.trimAscii.isEmpty then throw .missingContent
      pure (yaml, markdown)
  | [] => throw .invalidEnvelope

-- The supplied decoder reads one supported YAML mapping and rejects ambiguous keys.
def decode (yamlToJson : String → Except Diagnostic Lean.Json) (raw : ByteArray) :
    Except Fault Payload := do
  let some source := String.fromUTF8? raw | throw .invalidUtf8
  let (yaml, markdown) ← envelope source
  match yamlToJson yaml with
  | .ok (.obj header) => pure ⟨.obj header, markdown⟩
  | .ok _ => throw (.invalidYaml ⟨"YAML_INVALID", "Expected one YAML mapping"⟩)
  | .error diagnostic => throw (.invalidYaml diagnostic)

def formatDiagnostic : Fault → Diagnostic
  | .invalidUtf8 => ⟨"CARRIER_INVALID", "Carrier is not valid UTF-8"⟩
  | .invalidEnvelope => ⟨"CARRIER_INVALID", "Expected opening and closing YAML delimiters"⟩
  | .missingHeader => ⟨"YAML_INVALID", "YAML header is missing"⟩
  | .missingContent => ⟨"CARRIER_INVALID", "Markdown body is missing"⟩
  | .invalidYaml diagnostic => diagnostic

structure IssueRow where
  attempt_id : String
  filename : String
  filepath : String
  code : String
  message : String

inductive AffectedPath where
  | file (path : String)
  | subtree (path : String)
  deriving DecidableEq, Repr

inductive CapturedPath where
  | carrier (filename filepath : String) (bytes : ByteArray)
  | removed (affected : AffectedPath)
  | vanished (filename filepath : String)
  | unavailable (affected : AffectedPath) (filename filepath : String)
      (reason : Diagnostic)

inductive StagingEffect where
  | stage (filename filepath : String) (payload : Payload)
  | retire (affected : AffectedPath)
  | retireAndIssue (affected : AffectedPath) (row : IssueRow)

def classify (yamlToJson : String → Except Diagnostic Lean.Json)
    (attempt : String) : CapturedPath → StagingEffect
  | .carrier filename filepath bytes =>
    match decode yamlToJson bytes with
    | .ok payload => .stage filename filepath payload
    | .error fault =>
      let d := formatDiagnostic fault
      .retireAndIssue (.file filepath) ⟨attempt, filename, filepath, d.code, d.message⟩
  | .removed affected => .retire affected
  | .vanished filename filepath =>
    .retireAndIssue (.file filepath)
      ⟨attempt, filename, filepath, "CARRIER_VANISHED", "Observed file vanished before capture"⟩
  | .unavailable affected filename filepath d =>
    .retireAndIssue affected ⟨attempt, filename, filepath, d.code, d.message⟩

def plan (yamlToJson : String → Except Diagnostic Lean.Json)
    (attempt : String) (captured : List CapturedPath) : List StagingEffect :=
  captured.map (classify yamlToJson attempt)

theorem plan_has_one_effect_per_observation
    (yamlToJson : String → Except Diagnostic Lean.Json)
    (attempt : String) (captured : List CapturedPath) :
    (plan yamlToJson attempt captured).length = captured.length := by
  simp [plan]

open Anechoic.Programmatic.C211PathCheckpoint
  (Path Kind Observation FileVersion CheckpointChange CaptureOutcome Entry Snapshot ChildDigest)

inductive CaptureData where
  | file (bytes : ByteArray) (version : FileVersion)
  | directory
  | removed (descendants : Bool)
  | unavailable (descendants : Bool) (reason : Diagnostic)
  | vanished

structure Capture where
  ordinal : Nat
  path : Path
  data : CaptureData

def Capture.kind (capture : Capture) : Kind :=
  match capture.data with
  | .file .. => .captured
  | .directory => .directory
  | .removed descendants => .removed descendants
  | .unavailable descendants reason => .unavailable descendants reason.code
  | .vanished => .unavailable false "CARRIER_VANISHED"

def Capture.observation (capture : Capture) : Observation :=
  ⟨capture.ordinal, capture.path, capture.kind⟩

structure Batch where
  claimed : StageRequest
  captured : List Capture

abbrev StageReceipt := Anechoic.Programmatic.C211ProjectionHandoff.StageReceipt

private def isSubtreeBarrier : Kind → Bool
  | .removed true | .unavailable true _ => true
  | _ => false

private def hasNewerChild (capture : Capture) (observations : List Observation) : Bool :=
  observations.any fun obs =>
    obs.ordinal > capture.ordinal && obs.path != capture.path &&
      Anechoic.Programmatic.C211PathCheckpoint.containsPath capture.path obs.path &&
      (match obs.kind with | .captured | .directory => true | _ => false)

def resolve (captures : List Capture) : List Capture :=
  let observations := captures.map Capture.observation
  captures.filterMap fun capture =>
    let finalAtPath :=
      Anechoic.Programmatic.C211PathCheckpoint.finalObservation observations capture.path ==
        some capture.observation
    if isSubtreeBarrier capture.kind then
      let barriers := observations.filter fun obs => obs.path == capture.path && isSubtreeBarrier obs.kind
      if barriers.getLast? == some capture.observation then some capture else none
    else
      match capture.kind with
      | .captured =>
        if finalAtPath && !hasNewerChild capture observations then some capture
        else some { capture with data := .removed true }
      | _ => if finalAtPath then some capture else none

def preflight (issued : StageRequest) (generation : Option Nat) (batch : Batch) : Bool :=
  issued.version == wireVersion && batch.claimed == issued && issued.predecessor == generation &&
    Anechoic.Programmatic.C211PathCheckpoint.orderedBatch (batch.captured.map Capture.observation) &&
    batch.captured.all (fun c => !c.path.isEmpty || match c.data with
      | .directory | .removed true | .unavailable true _ => true
      | _ => false)

structure PlannedCapture where
  effects : List StagingEffect
  checkpoint : CheckpointChange

def prepareCapture (render : Path → String) (fileHash : ByteArray → String)
    (yamlToJson : String → Except Diagnostic Lean.Json) (attempt : String)
    (capture : Capture) : PlannedCapture :=
  let filepath := render capture.path
  let filename := capture.path.getLast?.getD "."
  let affected := fun subtree => if subtree then AffectedPath.subtree filepath else .file filepath
  let ancestorFiles := (List.range capture.path.length).map fun depth =>
    StagingEffect.retire (.file (render (capture.path.take depth)))
  match capture.data with
  | .directory => ⟨ancestorFiles ++ [.retire (.file filepath)], .upsert capture.path (.folder "")⟩
  | .file bytes version =>
    let effect := classify yamlToJson attempt (.carrier filename filepath bytes)
    let outcome := match effect with | .stage .. => CaptureOutcome.staged | _ => .rejected
    ⟨ancestorFiles ++ [.retire (.subtree filepath), effect],
      .upsert capture.path (.file (fileHash bytes) version outcome)⟩
  | .removed subtree =>
    ⟨[.retire (affected subtree)], .remove capture.path subtree⟩
  | .unavailable subtree diagnostic =>
    ⟨[classify yamlToJson attempt (.unavailable (affected subtree) filename filepath diagnostic)],
      .remove capture.path subtree⟩
  | .vanished =>
    ⟨[classify yamlToJson attempt (.vanished filename filepath)], .remove capture.path false⟩

private def testYaml (_ : String) : Except Diagnostic Lean.Json :=
  .ok (Lean.Json.mkObj [])

#guard (match plan testYaml "attempt"
    [.unavailable (.subtree "/p/broken") "broken" "/p/broken"
       ⟨"CARRIER_READ_FAILED", "Cannot enumerate"⟩,
     .carrier "AN-good.md" "/p/AN-good.md" "---\r\n{}\r\n---\r\nIntro\r\n## H\r\n## H\r\n".toUTF8] with
  | [.retireAndIssue (.subtree root) issue, .stage _ path payload] =>
    root == issue.filepath && path == "/p/AN-good.md" &&
    payload.content == "Intro\r\n## H\r\n## H\r\n"
  | _ => false)
#guard (match plan testYaml "attempt"
    [.carrier "AN-missing.md" "/p/AN-missing.md" "---\n{}\n---\n".toUTF8] with
  | [.retireAndIssue (.file path) issue] =>
    path == "/p/AN-missing.md" && issue.message == "Markdown body is missing"
  | _ => false)
#guard (match envelope "before\n---\n{}\n---\nbody" with
  | .error .invalidEnvelope => true
  | _ => false)

#guard (match plan testYaml "attempt"
    [.vanished "AN-raced.md" "/p/AN-raced.md",
     .removed (.file "/p/AN-removed.md"),
     .carrier "AN-good.md" "/p/AN-good.md" "---\n{}\n---\nbody\n".toUTF8] with
  | [.retireAndIssue (.file raced) issue, .retire (.file removed), .stage _ good _] =>
    raced == issue.filepath && issue.code == "CARRIER_VANISHED" &&
    removed == "/p/AN-removed.md" && good == "/p/AN-good.md"
  | _ => false)

end C211CarrierFormat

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
