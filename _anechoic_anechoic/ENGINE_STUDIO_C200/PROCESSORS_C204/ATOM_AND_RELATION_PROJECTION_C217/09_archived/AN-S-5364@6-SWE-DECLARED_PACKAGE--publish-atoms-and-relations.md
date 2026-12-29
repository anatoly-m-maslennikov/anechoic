---
atom_family: SPEC
atom_id: AN-S-5364
container:
  component: C217
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: archived
  version: 6
  updated_at: '2026-12-28T16:31:25Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5364@5
  - AN-S-5364@4
  - AN-S-5364@3
---

## Summary

publish_atoms_and_relations

## Purpose

Publish the validated Atom projection from staged carriers in DuckDB.

The Stage 1 target is **SQL-only carrier validation and projection** in the
same native batch transaction as C211 staging. No trigger starts projection.
Lean execution belongs to the Model, Structure and Architecture builders and
the Code-to-Lean comparison
against Formal Spec. It is not part of C211 intake, C202 transactions or C217
projection. Authored Formal sections are data on those paths, not executable
inputs. Lean may still express and check the Formal Spec for these components.

### Existing publication baseline (for comparison, not a runtime fallback)

For the first live slice, read the Canonical Model and bootstrap Templates
installed from the verified image payload. Consume the exact retained C211
foreground staging generation and its receipt. A newer staging commit does
not substitute for that generation. Native read-only access obtains the
candidate rows and installed basis. Run the compiled C213 instance validator
from the image's paired package against those candidates; do not run the Model
builder. Bind exactly one outcome per candidate to the staged input and Model
and Template basis. In the native C217 publication transaction, recheck the
same basis, retained attempt, candidate contents and complete outcome coverage
before publishing parsed Atoms, Relations, issues, `mrt_atoms`, and
`mrt_current_hashes`. Reject stale or mismatched inputs without publication.
DuckDB does not reimplement the instance rules. The published Active Project
Declarations are inputs to the later Canon builds. Shared ontology Manifests
belong to the installed Model basis, not the Project declaration input roster.
This endpoint does not run Canon builders itself.

The first live slice supports only the bootstrap `decision` and
`model_declaration` templates and the fixtures' direct component containment
(`IS_CONTAINED_BY`). Validate the admitted header and required sections against
the installed basis, and resolve containment against a pinned fixture
component identity. Preserve a Model Declaration's authored
`Formal Declaration` section for C213; C217 does not execute it. A supported rule's
invalid carrier yields a parse issue and is excluded from published Atoms.
An unsupported applicable rule blocks publication and readiness; do not
publish partial results as success. The synthetic preparation-row fixture
does not establish live validation.

In the exact-root native Project, resolve a Decision's containment against
its retained Project and Component identities. The standalone pinned fixture
Component is not an authority for a Decision created by a lifecycle tool.
Validate and publish a Decision's admitted lifecycle status without executing
its authored content; retain parse issues according to the existing rules.

For regular Canon input, extend the admitted Project projection to
`project_declaration`, `component_declaration`, `declared_package`, and
`import_declaration` and retain authored `solution` carriers. Preserve each
canonical template identity, carrier revision, and the exact admitted formal
sections, including Formal Solution wherever allowed. Only normalize the
historical Project template spelling after admission of its origin and
applicable layout; do not reinterpret a legacy combined Contract as a current
split Access and Contract. Resolve admitted containment from the retained
Project identities, not the bootstrap fixture component. For the real chain,
require one separately admitted tier −1 root Project Declaration with a
parentless Identity, and resolve each retained Component through that root.
For this Project the chain is C00 → C14 → C200. The root carrier can live
outside the control directory: C201 must admit its exact path into C211's
retained generation, without making the repository an unrestricted source
root. C217 must not rediscover it by filename or substitute a later revision.
Publish no successful regular projection for a missing, duplicate, foreign, or
parented root, or for a duplicate, cyclic or disconnected Component Identity.
Require the authored Component parent to equal the header's containment target;
resolve Declared Package and Solution ownership through the retained roster.
Read only the admitted literal identity layouts without evaluating authored
Lean. `IS_REPLACEMENT_FOR` is historical revision metadata, not a parent
edge. Keep the bootstrap refusal boundary for unsupported layouts or Relations.
Physical publication may read authored sections directly from the retained SQL
rows after comparing those rows to the validated input; do not duplicate all
section bodies in the transaction payload or silently skip the comparison.

For the Beta live-Project release gate, verify the full retained candidate
roster, not a subset of literal identity fixtures. In particular, admit
`table_ddl` carriers, including the staged-Atom column declaration, through their checked installed
Template and population rules; retaining the authored SQL does not grant
execution authority. Preserve the typed Identity sections needed by C214
as authored, with exact checked hashes. A candidate not admitted by the
installed Model must not gain admission through special-casing an Atom ID or
silently dropping it. Retain each original archived carrier and report its
validation issue without requiring migration for this release. Keep retained
Tickets in coverage but outside the Specification and Project Config
publication. Neither case substitutes for a required Active declaration.
Require full real-inventory coverage and a complete C217 commit on this Project
before testing C214.

For a regular C211 successor on the unchanged bootstrap basis, require the
Runtime-held preceding C217 commit and its writer. The retained C211 batch
must name that publication's staging generation as its predecessor.
Reconcile the complete retained snapshot, updating the existing MRT rows
and replacing C217's derived rows and issues in one transaction. The
current hash view stays attached to the same table. Advance only on the
matching reply. This mode does not reopen a prior Runtime or change Model
basis.

After the Runtime confirms C213 on that basis, C217 may reconcile the
already-published retained generation without a new C211 commit. Bind the
refresh invocation to the Runtime-held prior C217 publication and the
confirmed C213 writer, storage, server, and Model basis. Apply the same
exact-row guards and transaction settlement rules. C214 and C215 must not
start before the matching C217 refresh receipt. C201 must not announce
Ready during the handoff.

For a changed effective Project Model, require the confirmed C213 commit to
name the preceding Model basis it replaced. It must bind to the same Project,
Runtime, instance, storage and native server. Hold the preceding C217
publication and use its exact retained generation; a new C211 generation
cannot change basis. Verify the compiled C213 validator and compare the
committed Model and resolved Templates before computing publication. An
ordinary ingest cannot swap Model basis. Refresh all retained Atoms on the
changed basis before Structure, Architecture or C218 consumes the projection.
Derive the target definition from the complete effective Model and resolved
Templates. If the installed definition matches, reconcile; if it differs
and the changed-basis receipt is valid, use the explicit schema-replacement
operation. Guard the installed definition inside the write, replace the
owned table and dependent hash view in the same transaction, and reproject
all retained candidates. Refuse a mismatching installed definition on an
unchanged basis. A digest change alone does not authorize schema replacement.

### Atomic DuckDB projection (review)

Run C217's verified SQL explicitly in the same C202 transaction as C211's
staging writes. DuckDB does the validation and projection; C211 does not
interpret the Model or write an independent projection. C211 first reconciles
staging and ingestion issues under a checked transaction-local generation.
The projection SQL then selects both sides of the delta using `valid_from`
and `valid_until` equal to that generation number, and includes affected
dependents under the checked Model and Relation rules. A changed path alone
does not define validation scope. `started` → `done` is the final state change
only after projection succeeds; it does not start projection. Do not depend
on a trigger or trigger order.

C213 generates validation and projection SQL when it builds the checked Model
and resolved Templates. C217 verifies that generated artifact against the exact
committed basis and installs its own projection definitions. C213 does not
install or execute those definitions. DuckDB evaluates that SQL against the affected staged inputs
and their dependents, including Template selection, required sections and
retained Project/Component containment. Require exactly one outcome for each
candidate in the checked scope before publication. Route accepted rows to the
stored Atom and Relation intermediates and then to `mrt_atoms`. Route rejected
rows and their explicit reasons to `ops_parse_atom_issues`, removing stale
current projections. A retained Ticket counts once as outside the projection,
not as an invalid Atom. It stays in staging, creates no published Atom,
Relation or Model/parse issue, and does not block Model input selection
simply by being a Ticket. This does not suppress a Loader file/format error
or a genuine projection rejection. Do not define `mrt_no` or derive issues from a row's
absence in `mrt_atoms`. C211 file/format errors still go to its own staging
issue table. For Stage 1, defer general C213 Header and Property instance
validation to Stage 2. This does not defer C211 file/format admission,
required Atom identity and revision fields used to store rows, exact
retained Project/Component identity and containment, current-Template
selection, or required section checks. Deferral does not authorize legacy
headers or aliases, defaulting missing storage facts, or reporting complete
Model instance validation. Preserve explicit errors for unsupported rules
in the Stage 1 scope or incomplete evidence. An ordinary edit does not call
Lean, regenerate SQL, or start a worker. Reconcile the affected
stored parsed Atom and Relation rows, parsed issues and `mrt_atoms` within the
staging transaction. Remove superseded current rows and stale Relations;
preserve retained staging history. Keep the same Atom revision identity on a
move, and update its path. A terminal SQL error prevents the completion
commit. Require one confirmed native settlement for the exact admitted
Project, Model, generation and checked SQL artifact. Do not represent it as two
independent writer commits or use a readable `done` row as settlement evidence.

- **Fresh startup or release rebuild:** load the admitted source once into
  STG, then build INT/MRT on the Canonical Model. Install C217's paired table
  and hash view before writing those projection rows. The first projection
  supplies the exact Project Config input, not overall Ready. If applicable
  inputs produce a changed effective Model during startup, recreate INT/MRT
  from that same retained STG generation using the new checked artifact. An
  unchanged Model keeps the first projection; neither branch reloads source.
  `DraftC217RetainedRefresh.lean` guards the original startup marker, exact
  current retained generation and installed changed Model inside projection.
  Validate the complete live STG roster, including files unchanged by that
  generation. The ordinary delta path and a later committed generation
  cannot substitute. Unchanged Model, missing basis or incomplete coverage
  does not produce a reprojection. Do not write STG or advance its generation.
  `DraftC217RetainedPublication.lean` feeds that full roster into the existing
  C217 validation and INT/MRT writes. Rebuild the data even if the definition
  is unchanged; replace the table and dependent hash view only when their
  checked definitions require it. The proposed fresh C217 catalog adds one
  `atom_processor.ops_startup_reprojection` row for the changed branch, with
  the original C211 attempt key, issued C217 job, effective Model and checked
  artifact. `DraftC217StartupRefreshCompletion.lean` puts that row at the end
  of the same transaction, after exact coverage and INT/MRT publication.
  The Canonical marker is unchanged; neither ordinary intake nor an unchanged
  startup Model writes a reprojection row. C201 reads by the issued C217 job
  and checks against the original startup. Do not add a second write after
  commit. The catalog entry and joined owner handoffs still need qualification.
- **Incremental start:** verify the retained catalog and Model basis and bind
  the same checked projection SQL. Do not recreate the table or view. Reconcile a
  newly admitted foreground scan against retained staging, including changes
  made while stopped; require fresh correlated settlement before Ready.
- **Online Model change (deferred beyond the Stage 1 local release):** pin
  the exact retained generation and new basis;
  revalidate the full retained set even if the physical layout is unchanged.
  Keep the physical table if its definition is identical. Replace it and its
  dependent view only if their definitions require replacement. The new
  projection and its checked SQL must settle before consumers advance to the
  new basis. Ordinary staging cannot switch basis or run against a mixed basis.

This decision supersedes the trigger-backed, Lean callback and C202 validator-hook
proposals. No generated projection SQL is admitted until lowering and exact
ownership are checked. Compare accepted rows, rejected carriers and their issues,
and terminal errors on the admitted current-format Stage 1 scope against the
retained rules above, not just fixture carriers. Do not require parity for
the Header and Property instance rules deferred to Stage 2. The Formal blocks below still describe the
existing foreground path and are not an executable contract for the new one.

### Existing separate-process foreground handoff (comparison only)

In the separate-publication diagnostic, C201 calls this internal endpoint
only after matching the confirmed registration and first staging commit to
its independently admitted Project and C211 writer. A registration retained
after a failed stage does not authorize publication. The packaged Stage 1
path does not make this separate publication call.

C217 receives the Project, Runtime, instance, attempt, and generation as an
exact read selector, plus the observed staging receipts as data. No C211
loader object, adapter, credential, or live writer handle crosses this
handoff. C217 uses its own issued C209 reader on the same admitted database,
storage, and C202 instance to read the exact retained attempt and generation,
all candidate rows, and the installed Model and Templates. A newer attempt
or a successful database read cannot substitute for the staging receipt.

Compare the two confirmed effects, in order: `<attempt>/start` and
`<attempt>/stage`, each on the independently issued C211 writer, each with a
nonempty commit ID. The staging effect must equal the returned database
commit. Bind C213 validation and C217's exact row and layout guards to that
same staging basis, then correlate the `<jobId>/projection` commit to the
issued C217 writer. This changes no endpoint caller or owner. A known refusal
is not a publication. Unknown settlement is not retried even if the published
table can be read back.

The Draft Formal Solution below binds the exact RO observation and the
independently observed EP38 receipt before scoped validation and guarded
publication. Its formal native RO decoder, compiled C213 validation and SQL
lowering ports still require live implementation evidence. This Draft does
not replace the Active entry or supply a later-stage verification gate.
The isolated Draft Lean review uses these SHA-256 source pins:

- `DraftAtomProjectionScoped.lean`: `16f8b909543de0799283f6e84b63c601aed55dc11ac6b1b4ba509abf1ad59138`
- `DraftC217StageSelection.lean`: `1f6b27b3525689d841b23cf9bb1f0e4935b1f3b41b32ecd9732f9ac979a061d7`
- `DraftC217Publication.lean`: `f17f74231983767aff0c1a77a6879daeadcb6f7d47f4eb72603e8f4f6837daae`
- `DraftC217PublicationChecks.lean`: `40a6f4d7140cf5da48d7d12e5897eb08f3369706fc4ab239f6193609f75f74b3`

## Formal Identity

```lean
import DraftC217Publication

open Anechoic.Programmatic Anechoic.Programmatic.Endpoint
open Anechoic.Foreground Anechoic.AtomPublication.SeparateProcess
open Anechoic.LocalDatabase (Connection)

def endpoint_identity : EndpointIdentity := ⟨.atomProjection, "publish_atoms_and_relations", some .background⟩
def endpoint_id : String := "EP28"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := Anechoic.AtomPublication.SeparateProcess.access
```

## Formal Contract

```lean
def publish_atoms_and_relations (binding : FormalSpec.Api.IpcBinding) : FormalSpec.Api.IpcContract access :=
  Anechoic.AtomPublication.SeparateProcess.contract binding
```

## Formal Solution

```lean
def publication_evidence := Anechoic.AtomPublication.agrees_with_model

-- The scoped adapter supplies the C213 ModelEntity, input JSON and fixture resolvers.
-- No authored Lean is executed; unsupported rules or incomplete verdicts refuse the batch.
-- C217 uses one guarded write and reports only a correlated C217 database commit.

namespace publish_atoms_and_relations

@[imports] def imports : FormalSpec.SolutionImports :=
  [.db_adapter .ro, .db_adapter .rw]

end publish_atoms_and_relations

example : publish_atoms_and_relations.imports.within Anechoic.AtomPublication.SeparateProcess.access = true := by decide

@[endpoint]
def publish_atoms_and_relations (database : ProjectDatabase) (reader : Connection .ro)
    (pin : IssuedStagePin) (ports : Ports) (trace : String) (input : ProjectionInput) : PipelineReply ProjectionCommit :=
  Anechoic.AtomPublication.SeparateProcess.publish database reader pin ports trace input

example (binding : FormalSpec.Api.IpcBinding) :
    Anechoic.AtomPublication.SeparateProcess.solution_type (Anechoic.AtomPublication.SeparateProcess.contract binding) :=
  publish_atoms_and_relations
```
