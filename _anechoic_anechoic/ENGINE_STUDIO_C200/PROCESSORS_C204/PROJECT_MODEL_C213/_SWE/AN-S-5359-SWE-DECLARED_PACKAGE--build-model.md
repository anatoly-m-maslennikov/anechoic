---
atom_family: SPEC
atom_id: AN-S-5359
container:
  component: C213
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: active
  version: 4
  updated_at: '2026-12-28T16:31:25Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5359@3
  - AN-S-5359@2
---

## Summary

build_model

## Purpose

Build and publish the applicable Project Model and resolved Templates.
For the Stage 1 local release rebuild, start the fresh database with the
verified Canonical Model, resolved Templates, and paired projection SQL.
Load the admitted source once into STG and project it into INT/MRT on that
Canonical basis. Build an effective Project Model only if applicable Project
Config inputs are present in that projection. Compare the resulting Model,
not the fact that a build ran or that its inputs changed. If the Model is
unchanged, retain the Canonical projection. If it changed, publish the
checked Model and recreate INT/MRT from the same retained STG generation.
Do not load the source again. This is part of initial startup, not online
Model replacement in a serving Stage 1 instance.

Use the verified Canonical Model as the base. C213 reads Project Config
through its issued database reader, not from a C217 reply. In the same read
as the existing Project Config query, match the complete foreground marker
and the current retained C211 generation. A missing marker, a different
binding, or a newer committed generation is an explicit error, not an
empty input roster. Recheck that marker, the declaration roster and the
resolved Templates before publication. `DraftC213StartupConfig.lean`
declares the C213-owned query and composes these checks with it. Check Active
revision, Project ownership and the applicable Model Declaration Template. Keep exact carrier
identity, module identity and authored Formal Declaration; do not rediscover
files or use ordinary projected Atoms as executable Model inputs. Apply the
existing Model compiler's ownership, import and contribution admission rules,
including its distinct rejected-contribution and unavailable-compiler outcomes.

### Exact build and settlement (review)

Before invoking the Model compiler, C213 records one `pending` row in
`canon.ops_model_attempts` for the exact Runtime instance
and attempt. Use the ordered declarations already checked for the compiler,
not a second selection. Record exact Atom revisions, module and Template
identities, Formal Declaration bytes and the verified Canonical input basis.
Bind that compiler provenance to the original Loader attempt, retained
generation and Canonical artifact in the same `input_basis` value. Keep
that exact provenance distinct from the Formal source hash used for
change detection. Only confirmed settlement matching the issued precompile
write authorizes Lean to start. Refusal or uncertainty does not authorize
another write or a replay of the compile request.

Produce the effective Model, complete resolved Template catalog and paired
generated DuckDB validation and projection SQL from the checked compiler
environment. A catalog-only update, a Canonical SQL artifact for an extended
Model, or an unlowerable applicable rule is not a successful build. C213
supplies the verified SQL artifact; C217 verifies, installs and owns projection.
Lean remains a build step, not an ordinary staging dependency.

In one C213 settlement transaction, check the predecessor basis, the exact
selected publication and the matching `pending` row and input basis. If the
compiled Model equals the predecessor, record applied hashes and the attempt
settlement only. Do not build a replacement projection artifact or rewrite
Model or Template rows. If the Model changed, prepare its checked artifact
and publish Model, resolved Templates and applied hashes in that transaction.
Both paths settle only that attempt and persist the resulting Model and
artifact digests in its declared result columns. Keep candidate artifacts separate
from serving artifacts until settlement. Runtime observes those digests on
that exact attempt and compares the Model to the installed Model before
selecting the next projection. The artifact must match the checked package;
a reply or a bare `committed` row is not the startup Model outcome. Compiler refusal follows its existing terminal
error contract without publishing a candidate. An unknown publication reply
cannot authorize advancement, another write or a claim that a durable
`unknown` row was written.

The C213 commit is not Project Ready. C217 first reprojects the same retained
generation with the checked SQL. Only then may C214, C215 and lifecycle tools
use the new basis.

This replacement leaves the generic Canon attempt handoff unchanged for
other builders. Review the new EP25 Access against C213's Component
Declaration and the exact Stage 1 adoption set before activation.

## Formal Identity

```lean
import project.anechoic_structure
import ModelCompilerManifest
import DatabaseSolutionSteps
import SolutionEntry
import DraftC213StartupConfig

open FormalSpec Lean Anechoic.LocalDatabase
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Programmatic.StartupConfigReview (Selection guardStartupConfig)

def endpoint_identity : EndpointIdentity := ⟨.projectModel, "build_model", some .background⟩
def endpoint_id : String := "EP25"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := ModelCompiler.Contract.access
```

## Formal Contract

```lean
def build_model : FormalSpec.Api.IpcBinding → FormalSpec.Api.IpcContract access :=
  ModelCompiler.Contract.build_model
```

## Formal Solution

```lean
structure PreparedModelAttempt where
  writer : Connection .rw
  database_path : DatabasePath
  startup : Selection
  attempt : String
  input_basis : String
  canonical_layout : String
  roster : String
  templates : String

structure CompiledStartupModel where
  model : String
  applied_hashes : List SqlStatement

structure PreparedModelReplacement where
  projection_artifact : String
  model_and_templates : List SqlStatement

inductive ModelSettlement where
  | retained (predecessor : String)
  | changed (predecessor model projection_artifact : String)

structure ConfirmedModelPublication where
  outcome : ModelSettlement
  commit : CommitReceipt

private def parameters (p : PreparedModelAttempt) : List Json :=
  let source := p.startup
  let basis := Json.mkObj [("foreground_attempt", .str source.attempt), ("generation", .str source.generation),
    ("canonical_model", .str source.model), ("canonical_artifact", .str source.artifact),
    ("compiler", (Json.parse p.input_basis).toOption.getD .null)]
  [.str source.scope.instanceId, .str p.attempt, .str basis.compress]

private def guardedInputs (p : PreparedModelAttempt) : SqlStatement :=
  guardStartupConfig p.startup p.canonical_layout p.roster p.templates

private def readyToBuild (p : PreparedModelAttempt) : Bool :=
  p.writer.matches p.database_path p.startup.server &&
    [p.startup.scope.instanceId, p.attempt, p.input_basis, p.startup.model,
      p.startup.artifact, p.canonical_layout, p.templates].all (fun value => !value.trimAscii.isEmpty) &&
    (match Json.parse p.input_basis with | .ok (.obj _) => true | _ => false) &&
    match Json.parse p.roster with
    | .ok (.arr rows) => !rows.isEmpty
    | _ => false

private def pending (p : PreparedModelAttempt) : TransactionRequest :=
  ⟨p.writer, p.attempt ++ "/pending", guardedInputs p,
    [⟨"INSERT INTO canon.ops_model_attempts(instance_id,attempt_id,processor,input_basis,status) " ++
      "VALUES (?,?,'model',?::JSON,'pending')", parameters p⟩]⟩

private def publish (p : PreparedModelAttempt) (model artifact : String)
    (writes : List SqlStatement) : TransactionRequest :=
  let condition := " WHERE instance_id=? AND attempt_id=? AND processor='model' " ++
    "AND status='pending' AND input_basis::VARCHAR=?"
  let check := "SELECT CASE WHEN count(*)=1 THEN true ELSE error('C213 pending attempt basis changed') END " ++
    "FROM canon.ops_model_attempts" ++ condition
  let finish := "WITH completed AS (UPDATE canon.ops_model_attempts SET status='committed',updated_at=CURRENT_TIMESTAMP," ++
    "result_model_sha256=?,result_artifact_sha256=?" ++ condition ++
    " RETURNING attempt_id) SELECT CASE WHEN count(*)=1 THEN true " ++
    "ELSE error('C213 attempt did not complete') END FROM completed"
  ⟨p.writer, p.attempt ++ "/model", guardedInputs p,
    [⟨check, parameters p⟩] ++ writes ++ [⟨finish, [.str model, .str artifact] ++ parameters p⟩]⟩

private def settle (plan : TransactionRequest) (observation : TransactionObservation) (trace : String) :
    Except (CallError ModelCompiler.BuildFailure) CommitReceipt :=
  match classify_transaction_result plan observation with
  | some (.ok result) => .ok result.receipt
  | some (.error (.invalid_input message)) => .error (.invalid_input message)
  | some (.error (.internal_error (.database cause) atTrace)) =>
    .error (.internal_error (.database cause) atTrace)
  | some (.error (.internal_error (.transaction_aborted tx) atTrace)) =>
    .error (.internal_error (.database (.table_write_failed ⟨"canon", "ops_model_attempts"⟩ tx)) atTrace)
  | _ => .error (.internal_error (.database (.commit_outcome_unknown plan.transaction_id)) trace)

@[endpoint]
def build_model (p : PreparedModelAttempt) (trace : String)
    (submit : TransactionRequest → TransactionObservation)
    (compile : PreparedModelAttempt → Except (CallError ModelCompiler.BuildFailure) CompiledStartupModel)
    (prepareReplacement : CompiledStartupModel → Except (CallError ModelCompiler.BuildFailure) PreparedModelReplacement) :
    Except (CallError ModelCompiler.BuildFailure) ConfirmedModelPublication := do
  if !readyToBuild p then throw (.invalid_input "Expected exact nonempty prepared Project Model inputs")
  let first := pending p
  let _ ← settle first (submit first) trace
  let candidate ← compile p
  if candidate.model.isEmpty || candidate.applied_hashes.isEmpty then
    throw (.internal_error .compile_failed trace)
  let (outcome, artifact, writes) ← if candidate.model == p.startup.model then
    pure (ModelSettlement.retained p.startup.model, p.startup.artifact, candidate.applied_hashes)
  else do
    let replacement ← prepareReplacement candidate
    if replacement.projection_artifact.isEmpty || replacement.projection_artifact == p.startup.artifact ||
        replacement.model_and_templates.isEmpty then throw (.internal_error .compile_failed trace)
    pure (ModelSettlement.changed p.startup.model candidate.model replacement.projection_artifact,
      replacement.projection_artifact, replacement.model_and_templates ++ candidate.applied_hashes)
  let final := publish p candidate.model artifact writes
  let commit ← settle final (submit final) trace
  return ⟨outcome, commit⟩
```
