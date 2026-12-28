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
  status: draft
  version: 3
  updated_at: '2026-12-23T20:41:27Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5359@2
---

## Summary

build_model

## Purpose

Build and publish the applicable Project Model and resolved Templates.
For the Stage 1 local release, Studio serves the verified installed Model,
resolved Templates, and paired projection SQL. The online replacement flow
below is deferred: do not dispatch it in a running Stage 1 instance. This
does not defer building and verifying the installed package.

Use the verified Canonical Model as the base. Select Project Config
contributions only from the settled C217 input publication for the selected
Project and exact retained C211 generation. Check Active revision, Project
ownership and the applicable Model Declaration Template. Keep exact carrier
identity, module identity and authored Formal Declaration; do not rediscover
files or use ordinary projected Atoms as executable Model inputs. Apply the
existing Model compiler's ownership, import and contribution admission rules,
including its distinct rejected-contribution and unavailable-compiler outcomes.

### Exact build and settlement (review)

Before invoking the Model compiler, C213 records one `pending` row in
`canon.ops_model_attempts` (`AN-S-5906@1`) for the exact Runtime instance
and attempt. Use the ordered declarations already checked for the compiler,
not a second selection. Record exact Atom revisions, module and Template
identities, Formal Declaration bytes and the verified Canonical input basis.
Keep that exact provenance distinct from the Formal source hash used for
change detection. Only confirmed settlement matching the issued precompile
write authorizes Lean to start. Refusal or uncertainty does not authorize
another write or a replay of the compile request.

Produce the effective Model, complete resolved Template catalog and paired
generated DuckDB validation and projection SQL from the checked compiler
environment. A catalog-only update, a Canonical SQL artifact for an extended
Model, or an unlowerable applicable rule is not a successful build. C213
supplies the verified SQL artifact; C217 verifies, installs and owns projection.
Lean remains a build step, not an ordinary staging dependency.

In one C213 publication transaction, check the predecessor basis, the exact
selected publication and the matching `pending` row and input basis. Publish
Model, resolved Templates and applied hashes and change only that attempt to
`committed`. Keep candidate artifacts separate from serving artifacts until
that matching commit is confirmed. A confirmed reply identifies the
predecessor and new basis. Compiler refusal follows its existing terminal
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

open FormalSpec Lean Anechoic.LocalDatabase
open Anechoic.Programmatic Anechoic.Programmatic.Endpoint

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
  instance_id : String
  attempt : String
  input_basis : String
  predecessor : String
  guard_inputs : SqlStatement

structure PreparedModelPublication where
  model : String
  projection_artifact : String
  writes : List SqlStatement

structure ConfirmedModelPublication where
  predecessor : String
  model : String
  projection_artifact : String
  commit : CommitReceipt

private def parameters (p : PreparedModelAttempt) : List Json :=
  [toJson p.instance_id, toJson p.attempt, toJson p.input_basis]

private def pending (p : PreparedModelAttempt) : TransactionRequest :=
  ⟨p.writer, p.attempt ++ "/pending", p.guard_inputs,
    [⟨"INSERT INTO canon.ops_model_attempts(instance_id,attempt_id,processor,input_basis,status) " ++
      "VALUES (?,?,'model',?::JSON,'pending')", parameters p⟩]⟩

private def publish (p : PreparedModelAttempt) (candidate : PreparedModelPublication) : TransactionRequest :=
  let condition := " WHERE instance_id=? AND attempt_id=? AND processor='model' " ++
    "AND status='pending' AND input_basis::VARCHAR=?"
  let check := "SELECT CASE WHEN count(*)=1 THEN true ELSE error('C213 pending attempt basis changed') END " ++
    "FROM canon.ops_model_attempts" ++ condition
  let finish := "WITH completed AS (UPDATE canon.ops_model_attempts SET status='committed',updated_at=CURRENT_TIMESTAMP" ++
    condition ++ " RETURNING attempt_id) SELECT CASE WHEN count(*)=1 THEN true " ++
    "ELSE error('C213 attempt did not complete') END FROM completed"
  ⟨p.writer, p.attempt ++ "/model", p.guard_inputs,
    [⟨check, parameters p⟩] ++ candidate.writes ++ [⟨finish, parameters p⟩]⟩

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
    (compile : PreparedModelAttempt → Except (CallError ModelCompiler.BuildFailure) PreparedModelPublication) :
    Except (CallError ModelCompiler.BuildFailure) ConfirmedModelPublication := do
  if [p.instance_id, p.attempt, p.input_basis, p.predecessor].any String.isEmpty then
    throw (.invalid_input "Expected exact prepared Project Model inputs")
  let first := pending p
  let _ ← settle first (submit first) trace
  let candidate ← compile p
  if candidate.model.isEmpty || candidate.projection_artifact.isEmpty || candidate.writes.isEmpty then
    throw (.internal_error .compile_failed trace)
  let final := publish p candidate
  let commit ← settle final (submit final) trace
  return ⟨p.predecessor, candidate.model, candidate.projection_artifact, commit⟩
```
