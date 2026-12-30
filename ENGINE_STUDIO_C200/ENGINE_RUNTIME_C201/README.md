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

## Historical startup-read diagnostics

The standalone marker and owner-outcome reader checks cover deferred Model
and Structure operations. The installed launcher does not call those readers.
C217 still owns `atom_processor.ops_startup_reprojection` in its fixed
catalog, but Canonical-only startup does not write a refresh outcome.

## Local OrbStack Studio candidate

The `studio_db_kernel` stage builds the pinned native crate at
[`DB_SERVER_C202`](../DB_SERVER_C202/README.md).
The packaged stage copies the linked kernel and DuckDB library, not the crate
source, verification files, or tests.

Stage 1 runs one shared native DB Server and one resident ANECHOIC Loader.
The launcher opens and verifies each existing Project database or provisions
it only when absent. It uses the shipped Canonical Model without editing or
applying Project Config. One correlated EP38 return settles the foreground
operation before the existing services launch; there is no Project Ready
state or separate observation. The lifecycle owner writes to the selected
Project filesystem, and the query owner reads its database. Host verification
does not qualify the image.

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
layout without recreating them. Use the exact-IID runner below, not a mutable
tag.

In the trusted Runtime settings, pair each enabled container root with the
full absolute, canonical host folder used as that bind mount's source:

```toml
enabled_projects = ["/project"]
mcp_port = 7777

[mcp_project_folders]
"/project" = "/Users/operator/Work/My Project"
```

Every enabled root needs one explicit, distinct host path. `mcp_port` is the
container's MCP listener port and defaults to `7777` when omitted. Use a
positive integer from `1` through `65535`. There is no `--port` override and
no fallback after a failed bind. For Docker port forwarding, give Studio
`--listen 0.0.0.0` inside the container and publish only on host loopback.
For example, `-p 127.0.0.1:18870:7777` exposes the default container
listener at host port `18870`; use the host port in the client URL. If you
set a different `mcp_port`, change the container side of the mapping.
The installed Stage 1 container keeps its original
`127.0.0.1:7777 → 8000` mapping until a tested replacement.

Do not change the container roots, Project mounts or databases just to
change the public URL. The mode-0600 `session.json` reports the actual
bound listener port and host folders, not tokens or Runtime instance IDs.

### Connecting Pi and Codex to the candidate

Use the Streamable HTTP URL for the selected host Project and client session:

```text
http://127.0.0.1:<port>/anechoic/mcp?project_folder=%2FUsers%2Foperator%2FWork%2FMy%20Project&session_id=<encoded-client-session-id>
```

Percent-encode both values. Put the full host folder and the actual client
session ID in the URL at registration, not in tool arguments or custom
headers. Keep both values fixed throughout that MCP transport session. Do
not send a public bearer header or Runtime instance ID. The MCP library
still manages its separate transport session ID. Publish only on trusted
host loopback. Do not fall back to the bare URL or `/mcp`. `/health` and
private relay credentials remain separate.

- **Pi 1.12.0:** At `session_start`, an adapter can register `Anechoic` for
  Codemode using the explicitly selected host folder and
  `ctx.sessionManager.getSessionId()`. Do not substitute the working directory
  or register one static URL across sessions. Two disposable Pi sessions
  returned different selected Project rows inline; this does not install an
  adapter or change Pi's saved configuration.
- **Codex 0.180.0 app-server:** Do not use a shared
  `config/value/write` followed by `config/mcpServer/reload` for multiple
  threads. In a two-thread test, a call from the first thread used the second
  thread's URL after reload. For an already persisted, unsubscribed thread,
  the disposable test instead used `thread/resume` with that thread's ID and
  `config.mcp_servers.anechoic.url`; two resumed threads read their own
  Projects from the same app-server. This does not cover new empty threads,
  currently active threads, or ordinary Codex startup. Do not create a turn
  just to make a thread resumable. The legacy C65 installer and C49 hook do
  not support this URL contract as-is.

These client checks use disposable Runtime instances. They do not qualify
or install a replacement for the existing Stage 1 release.

### Packaged MCP tool gate

For the frozen Stage 1 candidate, run the functional smoke against its exact
image ID and the cases produced by that same build:

```sh
sh "ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/ENGINE_RUNTIME_C201__tests/run_orbstack_smoke.sh" \
  "$IMAGE_ID" "$NEW_EVIDENCE_DIRECTORY" 18870 --require-tools \
  --effect-cases "$CANDIDATE_EVIDENCE/stage1-effect-cases.json"
```

This requires the exact three-tool catalog, a complete inline query over
4 KiB from the selected database, persisted create/status/revision/copy file
effects, and their absence from the peer. The runner records the candidate
image ID and the disposable container's exit and removal. Ping or tool
discovery alone does not pass. Use the same IID for the live canary and manual
installation, and verify the tool catalog and a read-only query after install.
