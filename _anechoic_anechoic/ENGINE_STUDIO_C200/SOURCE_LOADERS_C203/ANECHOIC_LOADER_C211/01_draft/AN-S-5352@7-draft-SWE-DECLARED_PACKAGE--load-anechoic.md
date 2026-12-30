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
  status: draft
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
namespace C211CarrierFormat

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

structure Batch where
  projectBinding : String
  registrationId : String
  writerBinding : String
  attemptId : String
  predecessor : Option Nat
  captured : List CapturedPath
  checkpointDelta : Lean.Json

structure StgCorrelation where
  project : String
  runtime : String
  instanceId : String
  database : String
  writer : String
  registration : String
  attempt : String
  predecessor : Option Nat
  generation : Nat
  transaction : String
  deriving DecidableEq

structure StageReceipt where
  correlation : StgCorrelation
  commitId : String

def matchesReceipt (issued : StgCorrelation) (retained : StageReceipt)
    (reply : StageReceipt) : Bool :=
  reply.correlation == issued && retained.correlation == issued &&
    !reply.commitId.isEmpty && reply.commitId == retained.commitId

private def issued : StgCorrelation :=
  ⟨"p", "r", "i", "db", "writer", "watch", "attempt", some 4, 5, "txn"⟩
#guard matchesReceipt issued ⟨issued, "commit"⟩ ⟨issued, "commit"⟩
#guard !matchesReceipt issued ⟨issued, "commit"⟩ ⟨{ issued with registration := "other" }, "commit"⟩
#guard !matchesReceipt issued ⟨issued, "commit"⟩ ⟨issued, "other-commit"⟩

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

The abstract commit port below must validate the exact binding and predecessor,
then settle the STG changes and checkpoint together. It has no file-read or
projection port. Its concrete checked lowering and existing EP38 receipt
support must be reconciled before promotion.

```lean
open C211CarrierFormat

@[endpoint]
def load_anechoic (yamlToJson : String → Except C211CarrierFormat.Diagnostic Lean.Json)
    (commitStaging : C211CarrierFormat.Batch → List C211CarrierFormat.StagingEffect →
      PipelineReply C211CarrierFormat.StageReceipt)
    (batch : C211CarrierFormat.Batch) : PipelineReply C211CarrierFormat.StageReceipt :=
  commitStaging batch (plan yamlToJson batch.attemptId batch.captured)
```
