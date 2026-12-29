---
atom_family: SPEC
atom_id: AN-S-5330
container:
  component: C201
tier: 2
context:
  template: declared_package
  viewpoint: SWE
state:
  status: archived
  version: 5
  updated_at: '2026-12-28T23:41:32Z'
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5330@4
---

## Summary

start_project

## Purpose

Accept startup for the admitted Project. Report readiness after Engine Runtime
reads the exact startup's required owner outcomes from that Project database
through C209. Start only the Loader and Processors needed for this startup.
Use only C209 and C210 imports across Component boundaries. Owner launch and
registration are not completion; do not wait for their operation replies to
decide Ready. For a release candidate that
requires Atom tools, do not expose the Project tool binding until C214 has
confirmed Structure on the same Model basis and C218 has verified the issued
binding. The binding must match the admitted Project root and control root,
Runtime and instance, selected DB and storage, confirmed C217 generation and
Model basis, and the C214 publication. C218 verifies its own issued read
handle and committed basis before making its port visible. C221 separately
verifies its own read-only opening, Project credential and captured data
basis; C218 and C221 may not share a credential or handle. No caller-supplied
path, grant, or basis may substitute for these owner-held inputs. Verification
must not write an Atom or stage source. A Project readiness reply alone is
not proof of tool availability.

C201 coordinates startup. Backend and MCP consume the matching Ready binding
through their declared boundaries. C214 owns Structure writes; C218 has a
separately issued Project-scoped read handle and owns lifecycle file effects.
Do not make C201 the Structure, lifecycle, or query owner. Do not use another
owner's grant, broaden a transport component's Access, or fall back to Current.
Use only declared component imports and supported owner entrypoints. Review
and amend the owning Access declarations before implementing any missing edge.

If a required owner handoff refuses or has unknown settlement, expose no tool
binding for it and stop this release path without retry. Verify the production
launcher and real MCP operations in the pre-build local functional gate. Do
not count tool advertisement alone as successful lifecycle or query behavior.

### Atomic foreground readiness (review)

Keep the public tool contracts unchanged. Through C209, require the marker
written only after the exact coverage check inside the initial foreground
transaction. Its visibility in the admitted Project database proves commit
of that transaction, not receipt of a C202 reply. Match the issued startup,
attempt and transaction, Project, Runtime instance, database and storage,
C202 server, selected generation, Model basis and exact C217 SQL artifact.
The opaque reply commit ID is not part of this marker. Read the one attempt
from the admitted database by its issued `attempt_id`, returning `status`,
`attempt_id`, `generation` and the complete marker columns declared by the Loader for `anechoic_loader.stg_ops_load_attempts`.
Compare the returned marker against the independently expected binding;
do not filter out a mismatched marker and treat it as absent. The database
label does not by itself verify the database file: the C209 read must use
the handle for the selected database on the admitted C202 server. A `done`
readback or an unmatched marker cannot substitute for that evidence. Read for the issued
startup on the existing 100 ms Runtime cadence while the operation is pending.
An absent marker leaves the Project not Ready and does not alone imply a
failed write. Do not re-dispatch the load, retry a failed read, or impose a
deadline. Stop observing on settled completion, an observed terminal error,
or shutdown. Refused or unknown settlement cannot expose Ready.

Observe the existing EP38 exchange separately from the 100 ms database
reads. Do not wait for its successful reply or use its staged payload as
Ready evidence. If EP38 reports `read_source` before dispatching EP23,
terminate this startup with that error even when no attempt row exists. Keep
its independently matched registration for EP39 only. Preserve only
correlated confirmed effects; a broken exchange reports unknown transport
settlement, not a database abort or a confirmed stop. Neither error starts a
second attempt. Do not open another channel or create an error-report row.

For a fresh database, the first foreground marker proves the Canonical
projection, not that the effective Model is final. Use the projected Project
Config of that exact STG generation. If there are applicable inputs, build
the Project Model and compare the result. To skip that build, require one
checked empty roster using the same owner-declared query and the admitted
Canonical layout. A missing row, unreadable roster, or nonempty roster
cannot justify skipping the build. Only an actual Model change
requires recreating INT/MRT, using the same STG generation without reloading
source. Do not expose tools while this startup decision or its resulting
projection is pending.

On actual Model change, launch the one-shot C217 startup refresh on the
already selected database. Issue it for the original committed foreground
attempt and retained generation, with the exact checked C213 outcome.
C217 owns the refresh and its completion record. Runtime observes the
exact committed record through C209. The task reply alone cannot advance
readiness; terminal refusal, unknown outcome, or shutdown stops startup.

While C211 holds continuous dispatch, prepare the Ready basis from the
final projection, the matching committed C214 Structure attempt and
basis, and distinct C218 and C221 owner evidence. Retain this exact
preparation and record issuance before sending the one private C211
continuation on the existing registration. Bind it to the admitted
startup, Project, Runtime instance, server, database, storage, original
attempt and generation, final publication, Model and artifact, and the
Structure attempt and basis. The unchanged branch releases the original
program with no refresh; the changed branch activates the final checked
program once. Preserve the ordered watcher observations.

Publish Ready only after C211 confirms that exact preparation; use the
retained basis without rereading the latest staging generation after
continuous dispatch can advance it. Missing evidence stays pending;
refusal, malformed or mismatched evidence, unknown outcome, or shutdown
prevents Ready. Do not reissue EP38, remove or re-register, recapture
source, or replace a program online.

Keep C214's matching Structure settlement, C218's verification of its own
issued binding, and C221's independent scoped RO opening. These consumers
must match the same confirmed publication. Runtime observes the installed
Model, Templates and projection layout through C209; C217 still owns a fresh
layout installation. Retained observation does not write or repair. Readiness
requires the matching persisted owner outcomes, not application replies,
ordinary readback or `done` alone. Owner observations do not grant calls or
issue credentials.

`DraftC201MarkerRead.lean` supplies the exact foreground read and decoder.
`DraftC201ModelOutcomeRead.lean` reads the issued C213 attempt, checks its
original startup and the installed Model, and compares the artifact to the
independently checked package. A missing or pending build is not an empty
Project Config result. `DraftC201ReadStartupProjection.lean` constructs the
C209 reads on the admitted connection, in order, stopping the observation
on missing evidence or reporting an explicit error on inconsistent results.
It neither dispatches work nor accepts a summary in place of those reads.
`DraftC201StartupConfigRead.lean` checks the no-build decision on that same
connection. `DraftC201StartupModelProjection.lean` selects whether
to retain the Canonical projection or reproject the same STG on a changed
Model.
`DraftC201FinalStartupProjection.lean` requires separate exact evidence if
reprojection was selected; the initial marker cannot supply that evidence.
Only after the final projection is verified, `DraftC201StructureOutcomeRead.lean`
queries the issued C214 attempt and Project singleton on the same connection.
It checks the original foreground, final projection and the identity snapshot.
The Formal solution requires that result, the matching C211 startup
activation, and separate C218 and C221 bindings before publishing Ready.
The operator request and reply types remain the same.

## Formal Identity

```lean
import C201

open FormalSpec Anechoic.Programmatic
open Anechoic.Programmatic.Endpoint (EndpointIdentity)
open Anechoic.Programmatic.RuntimeStart (Request StartedProject)
open Anechoic.Programmatic.DatabaseStartupReview (StartupProgress)
open Anechoic.Programmatic.RuntimeProjectAdmission (ProjectAdmission)

def endpoint_identity : EndpointIdentity := ⟨.engineRuntime, "start_project", some .runtime_start_stop⟩
def endpoint_id : String := "EP11"
```

## Formal Access

```lean
def access : FormalSpec.Api.Access := Anechoic.Programmatic.RuntimeEndpoint.access
```

## Formal Contract

```lean
def start_project (binding : Api.IpcBinding) : RuntimeEndpoint.Contract access :=
  Anechoic.Programmatic.RuntimeStart.contract binding
```

## Formal Solution

```lean
@[endpoint]
def start_project (installed : InstalledFramework) (admission : ProjectAdmission)
    (registry : ServingRegistry) (state : RuntimeState) (observed : StartupProgress)
    (trace : String) (request : Request) : RuntimeEndpoint.Reply StartedProject :=
  Anechoic.Programmatic.DatabaseStartupReview.start_project installed admission registry state observed trace request
```
