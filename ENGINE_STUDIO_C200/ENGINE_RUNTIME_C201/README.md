# C201 bounded live staging owner

`test_support/live_owner/live_project_owner__shared.py::LiveProjectOwner` is the legacy native
diagnostic for single-use startup. The direct staging and separate-publication
fixtures live under `test_support/`, which is excluded from the Studio image. A trusted
`LiveProjectAdmission` fixes one canonical Project, DB file, private socket,
C202 binary/grant file/runtime health token, C209 bearer and exact issued
contexts. Its `catalog(adapter_for, mode)` fixture port installs/checks C211
DDL using real C209 against that same C202 database. It cannot publish Ready,
issue production grants, or start C217, Canon, Backend, or MCP. This private
single-use rule does **not** change public C201 repeated Start semantics.

`start("fresh", attempt, generation)` probes authenticated C201 health and
exact server instance, provisions once (occupied DB refuses), opens its own RW
writer, prepares the catalog and starts the watcher/staging. `start("reopen",
...)` opens the existing database first (missing DB refuses), checks the
catalog, and stages a new foreground attempt without erasing prior history.
Neither mode falls back to the other. `poll` checks child liveness before
staging. A failed/unknown stage retains the staging cursor for inspection;
unknown create never automatically reopens. `stop` definitely closes/joins
the watcher before terminating/reaping the owned server; failure to close
retains server ownership and does not report completion. A new owner after a
clean stop may explicitly reopen; unknown restart remains unreconciled.

The executable native startup controls are `ENGINE_RUNTIME_C201__tests.live_project_process`
with one argument `$C202_BINARY`; run from the disposable archive with the same
Python and dynamic loader settings used below. It checks fresh, occupied
fresh refusal, missing reopen refusal, compatible reopen with retained DB
history, pre-dispatch health/exit failure, and definite watcher/child stop.

`ProjectStagingRuntime` takes a `ProjectStagingBinding`: canonical Project
and control roots, the admitted scope, an issued C209 RW handle, and separate
C211 statement and batch grants. It assumes an already prepared native C202
server and installed C211 catalog. It does not provision a DB, issue grants,
implement EP11 startup, call C217, or report Project readiness.

The diagnostic owner starts one C30 watcher before preparing the foreground
inventory. C211 independently checks that inventory and stages it. `poll` submits
one admitted event batch against the last correlated generation. It advances
that generation only on the matching start and stage receipts. Failures
freeze dispatch and preserve the submitted request and observed events in
memory. An unknown commit is not retried, even if DB readback shows the write.
`stop` closes and joins the watcher before releasing local watcher ownership;
it retains unresolved staging evidence. There is no durable cursor or
restart reconciliation yet.

## Native process check

Use an isolated Git archive with the candidate files overlaid, the Engine
Python environment, and a `c202-native-open` C202 binary with the pinned
DuckDB library on the dynamic loader path. From the archive root:

```sh
PYTHONPATH="$PWD:$PWD/LAYER_4_ENGINE_STUDIO_C14" "$ENGINE_PYTHON" -B -m \
  ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.runtime_staging_process \
  "$C202_BINARY"
```

The test provisions disposable DBs and private sockets. Its happy path uses
resident `start_loaders` and `stop_loaders`, checking foreground staging,
independent watcher commits, exact edit and rename history, and settled child
shutdown. The existing direct-owner diagnostic still verifies foreign
capability refusal, a known DB refusal without cursor advance, and a real
commit whose reply is dropped without redispatch or cursor advance. It is not
a packaged fallback. The test fixture issues grants; the Runtime owner only
consumes them.

### Isolated packaged resident startup

Run `ENGINE_STUDIO_C200.ENGINE_RUNTIME_C201.ENGINE_RUNTIME_C201__tests.native_packaged_resident_staging`
with the host package path and pinned native C202 binary path. It verifies that
both disposable Projects reach initial Ready through one resident C211, then
reopen the same database files in a new run. The retained branch verifies the
identity-pinned catalogs, Model and C217 layout before launching C211; it runs
no persistent schema setup or Model bootstrap. C201 correlates a new EP38
foreground commit, and C217 reconciles using the verified layout before Ready.
The test checks file identity, preserved staging history, new Atom and relation
rows, unchanged persistent catalog objects and one EP39 removal per Project
before the shared child exits.

This is a historical separate-publication diagnostic, not the default
launcher or a release gate. The default launcher uses the atomic path below;
it does not require another publication commit or a per-edit receipt handoff.

## Stage 1 persisted startup reads

`_atomic_resident.py::AtomicResidentProject.observe_startup_outcomes` takes
`_startup_outcomes.py::StartupReadPins` after the exact foreground marker has
settled. This internal seam takes one tick on the held C201 C209 reader. It
rechecks the marker, reads the checked-empty Canonical Project Config or the
issued C213 Model outcome, reads the issued C217 job only for a changed Model,
and then reads the issued C214 attempt with the current Project singleton.
Missing pins or outcome rows stop that tick; a correlated pending Model row
also stops that tick. A missing checked-config snapshot, a nonempty roster,
a present noncommitted Structure row, and any refused or mismatched read are
terminal. No read is retried after a terminal failure. An observed final
projection and Structure are evidence, not Ready.

The existing C201 `open_read`/`read_sql` grant is scoped to the admitted
Project database and server. Pinned native C202 accepts these queries on the
same issued connection when the relations exist. The changed-Model read needs
`atom_processor.ops_startup_reprojection`, which the Active installed C217
fixed catalog does not create; the native test supplies the review DDL only
in a disposable database. An absent relation or missing outcome columns in
an older catalog surface as a read failure, never a missing outcome row.
Nothing here migrates a catalog, dispatches an owner, adopts a revised C211
program, or binds tools. Production Ready remains withheld.

## Local OrbStack Studio candidate

The `studio_db_kernel` stage builds the pinned native crate at
[`DB_SERVER_C202`](../DB_SERVER_C202/README.md).
The packaged stage copies the linked kernel and DuckDB library, not the crate
source, verification files, or tests.

Stage 1 runs one shared native DB Server and one resident ANECHOIC Loader.
The default launcher opens and verifies each existing Project database or
provisions it only when absent. It observes the confirmed foreground commit
for staging and projection in the same transaction. The downstream owner
handoffs and tool bindings are not yet joined into this path, so the marker
cannot start Backend or MCP. Required Architecture dispatch and candidate
qualification are still open. Do not treat host startup as an accepted image.

Run the candidate builder with the verified, extracted Linux ARM64 Lean
sysroot in `LINUX_LEAN`. The pinned `python:3.14.7-slim` preparation image
must already be available in OrbStack. The builder stages the locked Linux
wheels and checks the toolchain while configured Static runs. Only after
Static and the required host checks pass does it compile and seal the Linux
Architecture imports and prepare a fresh `studio_canon` context from the
same frozen source. It does not take a prebuilt Canon context.

```sh
sh ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/build_studio_candidate.sh \
  "$HOST_PACKAGE" "$LINUX_LEAN" anechoic-studio:local "$CANDIDATE_EVIDENCE"
```

The candidate build requires byte-identical Canonical Model JSON in the
Linux context and the Model checked by the frozen host gates. The C217
compilation records its resolved Formal source hashes, including the generated
hash-view module. The candidate gate regenerates those pins from the frozen
source and checks the compiled objects and packaged Active DDL against the
Linux checksum inventory. The image rechecks the pinned inventory and Model
digest after copying that context.

For the 15-minute test target, retain `pre-smoke-test-suite.elapsed-ms`
(from the beginning of Static through native process completion, including
case generation and Linux compilation on that path) and the exact-image
`smoke.elapsed-ms` (including clean
shutdown). The live canary records both durations and its own elapsed time
through cleanup, with a total and comparison against the target. The timing
files accompany, but do not replace, passing case and image receipts. Docker-only
build wait and manual pauses are not charged.

Start a **new** container for each disposable run. Publish the host port only
on loopback. C207 binds the container interface so that port forwarding works;
C206 does not publish a port. `PROJECT` and `SETTINGS` must be absolute host
paths, readable by the container. The fixed Project database is
`$PROJECT/.anechoic_runtime/project.duckdb`, separate from the launch state
under `/var/lib/anechoic`. For this fresh smoke, prepare an empty
`$PROJECT/.anechoic_runtime` writable by the container's `anechoic` user, and
mount only that subdirectory writable if the Project sources are read-only.
Use new disposable Projects for fresh smoke. The default retained branch
checks the existing file identity, owner catalogs, Model and projection
layout without recreating them. The mode-0600 session file is ephemeral and
contains Project credentials; do not copy it to logs or share its contents.
Use the exact-IID runner below rather than a mutable tag or a readiness-only
diagnostic.

### Packaged MCP tool gate

For the frozen Stage 1 candidate, run the functional smoke against its exact
image ID and the cases produced by that same build:

```sh
sh "ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/ENGINE_RUNTIME_C201__tests/run_orbstack_smoke.sh" \
  "$IMAGE_ID" "$NEW_EVIDENCE_DIRECTORY" 18870 --require-tools \
  --effect-cases "$CANDIDATE_EVIDENCE/stage1-effect-cases.json"
```

This requires the exact three-tool catalog, an inline query on the selected
Model basis, real create/status/revision/copy file and publication effects,
and absence of those Atom IDs from the peer. The runner records the candidate
image ID and the disposable container's exit and removal. Readiness and MCP
ping alone do not pass. The historical readiness-only image failed at
`tools/list` (`.anechoic_tmp/beta-orbstack/tool-contract.uT4f1H/`). No new
image has passed this gate; use `build_studio_candidate.sh` and the Local Release
acceptance gates for release candidates.
