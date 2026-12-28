# C211 ANECHOIC Loader (Studio)

| Active endpoint | Live entry | Formal definition |
| --- | --- | --- |
| EP23 `load_anechoic`, AN-S-5352@3 | `load_anechoic__shared.py::load_anechoic` | `AnechoicLoadSolution.lean`, `AnechoicStageSql.lean`, and the Active Atom's Formal Solution |

The adjacent sidecar pins the exact Active revision. In packaged Stage 1,
Engine Runtime starts one resident ANECHOIC Loader and passes the admitted
Project inputs and existing C209 grants through its startup pipe. The loader
opens its issued writer. Runtime calls `start_loaders` and `stop_loaders`
over the existing Unix JSON Lines socket; the endpoint ownership transfer
in the Spec remains pending. `_registration.py` owns foreground and later
watcher batches and calls `load_anechoic` locally. The packaged load uses the
paired Projection SQL in the same C209 batch as the versioned staging writes.
A foreground load independently inventories the admitted roots, matches the
proposed paths, and rechecks them after capture via the bounded C210 File
Adapter. The direct staging path remains only in legacy diagnostics.

The Stage 1 owner-local slice in `_watcher.py` owns a single C210 observer and
uses `WatcherAdmission` for its registrations. It schedules recursive root
watches and a non-recursive watch of the optional exact Declaration's parent,
filtering that latter watch to the Declaration itself. Draining yields folded
`Change` batches tied to individual live registrations, not staging receipts.
Complete moves within one Project can retain both paths; moves between Projects
emit separate removed/created effects. Routing does not infer missing native
notifications or enumerate descendants from directory-only events. The
resident registration uses this watcher for EP38/39 and subsequent edits.

## What was copied, removed, changed, and added

- **Copied:** C30's bounded YAML/framing parser into `_carrier_syntax.py`;
  reused C30's CommonMark section parser. C59's path-delta pattern informed
  the new SQL lowering. Neither legacy implementation was modified.
- **Left out of Studio:** standalone capture database/process, archive passes,
  Model/Template validation, containment and relationship materialization,
  projection and Workbench integration, duplicate Atom identity resolution,
  and a second watcher. These do not implement EP23.
- **Changed:** the staged representation is filename, path, authored header
  JSON, and authored section JSON. C211 keeps the author's header keys and
  top-level section names; it does not construct Model fields. LF line endings
  and outer section newline separators are normalized, but Markdown indentation
  and trailing spaces are retained. Missing or malformed framing is a source
  issue; being invalid against the Project Model is not a C211 issue. Rename
  expires the source version and stages the destination. A malformed replacement
  expires the old current version and records the format issue.
- **Added:** C209 attempt/start and confirmed-failure writes and an atomic
  versioned staging batch. C211 writes only its three declared tables and uses
  one connection-local temporary capture table. It returns the exact staging
  generation and the C209-confirmed commit in `PipelineReply`. Expected
  failures use the same reply with primary/additional errors, trace and
  confirmed receipts; only unexpected implementation faults propagate.
  An uncertain stage write ends the
  request with the confirmed start receipt but no failed marker or retry. If
  the failure-marker write itself becomes uncertain, `LoadError.is_unknown`
  is true even though the original capture or staging error remains primary.
- **Native compatibility fixes:** C202 explicitly registers the pinned,
  statically linked DuckDB JSON extension without enabling dynamic loading.
  The Lean and Python SQL preserve JSON literal `null` in the `NOT NULL`
  staging columns instead of passing through a SQL NULL.

## Verification

- `ANECHOIC_LOADER_C211__tests/test_project_watcher.py` runs with `unittest`
  using the real C210 `FileObserver` over a deterministic watchdog dispatcher
  and disposable Project directories. It covers exact watch removal, raw-path
  routing, ambiguity, and moves without assuming native event completeness.
- `C211DatabaseAlignmentChecks.lean` checks spec-to-spec admission and receipt
  settlement. As a staging-only regression for `AN-S-5352@3`, `verify.sh`
  generates 28 deterministic cases with `C211LoadCases.lean` and runs
  `ANECHOIC_LOADER_C211__tests/c211_generated.py`. That executes the
  bound Python endpoint against Lean's admission and capture verdicts and exact
  ordered staging SQL/parameters (ignoring non-semantic JSON ordering). The
  test also checks refused calls never capture/write and injected uncertainty
  never causes a retry or a failed marker. Three cases derive verdicts from the
  compiled C213 Decision Model: valid, zero revision, and missing ID. All three
  must stage as parsed carriers without format issues. Source binding is a separate AST check.
- The release verifier exports Active `AN-S-5352@5` atomic vectors with
  `ANECHOIC_C211_ATOMIC_CASES`. Before building, the release wrapper runs
  `ANECHOIC_LOADER_C211__tests/c211_atomic_generated.py` on that export. It checks
  the Active source digest, ordered C209 statements and parameters, coverage
  result position, and confirmed effects for foreground, continuous, and
  invalid capture. This uses recording ports; it does not execute SQL or
  replace native process verification.
- `ANECHOIC_LOADER_C211__tests/c211_validation_controls.py`, run by `verify.sh`, checks deliberate
  violations in temporary copies. Controls cover the pin, typed reply, watcher
  and original-component scope, bound DB endpoint, declared SQL, uncertainty,
  refusal lifting, Model-independent staging, batch authority, transaction-result
  validation and the required C203 → C211 edge. A control's setup failure does
  not count as a rejection.
- `ANECHOIC_LOADER_C211__tests/c211_process.py PATH_TO_C202_BINARY` runs from an isolated Git archive
  copy with the candidate spec and implementation overlaid. Use the Engine
  Python environment (PyYAML, markdown-it-py, Pydantic, and watchdog), set
  `PYTHONPATH` to the copy's `LAYER_4_ENGINE_STUDIO_C14` for the shared Runtime
  settings, and use a `c202-native-open` build linked to the pinned DuckDB
  library. The test uses the real parser and C209/C202 boundary with a private
  socket and a fresh database. It also uses a real C30 watcher and the default
  bounded File Adapter to load, edit, and move a disposable copy of the active
  C211 Atom (`AN-S-5352`). It compares the retained authored header and sections
  before and after the edit, including indentation and trailing spaces. It also
  reads back retained generations, issues, model-independent rows, failures, and literal
  JSON null. The relay drops actual committed replies for stage and failure-marker
  writes. Both report uncertainty without retry; a lost failure-marker reply
  retains the original error and claims no marker receipt. Set
  `ANECHOIC_C211_LOAD_CASES=/absolute/path/cases.json` for `verify.sh`, then pass
  `--model-cases /absolute/path/cases.json` to `c211_process.py` to replay all
  three Model vectors as real carriers through the parser and database.

These checks do not qualify the release. The packaged Runtime owns startup
and shutdown; the Loader owns watcher registration and executes the checked
Projection program alongside staging. The native Runtime diagnostics exercise
resident startup and edits, but do not replace configured Static, the full
checked Spec adoption, or exact-image smoke and canary.
