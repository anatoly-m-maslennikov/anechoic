# Endpoint source integrity advisory

`static_endpoint_integrity.py` is a read-only, no-Lean prototype. It is not called by Static or the release verifier. Findings exit 0; unreadable inputs exit 2. No result changes admission or permissions.

- **Confirmed:** duplicate literal Active EP IDs or provider/name keys; component-ID import shape for Active packages named by the visible, unindented `check_entry_manifest` calls with a guarded entry kind. The script reads `verify.sh` as text, not as shell code. Its import predicate mirrors the verifier's line-oriented awk rule (C locale), with a parity test against the existing awk fragment. This is not a comprehensive import audit.
- **Unresolved:** a literal `requiredCalls` edge has no literal Active carrier match, or its target is explicitly deferred in `EndpointAdmission.lean`. An unmatched edge may belong to a later slice or to a target defined by Lean outside the Active source join. It is not a confirmed missing formal target or a Stage 1 error.
- **Unknown:** unsupported source shapes, including the computed `requiredCalls` tail. Only literal members of the leading list are checked. No helper calls, comprehensions, or generated edges are evaluated. A matched key says nothing about caller authorization or whether the target is callable.
- **Hint:** no matched literal inbound reference. APC, local, public tool, Seed and computed calls can legitimately have none. This is not a dead-code or reachability check.

Carrier discovery uses `studio_atoms` plus the policy verifier's Active provenance and package helpers, and reads the existing registration for Component declarations. Draft, Ready and archived paths are not considered Active, including under review environment flags. The initial run saw 39 literal Active Endpoint/Seed identities, 43 literal calls with 29 distinct matched targets, no duplicates, two confirmed import findings (EP27 `import SolutionImports`, EP28 `import DraftC217Publication`), nine unresolved edges, one computed tail and ten coverage hints.

## Ordered review of an Active change

Use `review_active_formal.sh` for a blocking, scoped review of an emitted entry or proof. Unlike the advisory above, it uses the release verifier’s own source emission and component-ID import predicate. It does not replace configured Static or the full Architecture gate, and does not execute the exported cases.

```sh
formal=_anechoic_anechoic/ENGINE_STUDIO_C200/_SPEC/FORMAL_LEAN/programmatic-endpoints
sh "$formal/review_active_formal.sh" \
  "$host_package/lean/bin/lean" "$host_package/model-package" "$host_package/model.json" \
  "$static_evidence/static-active-carriers.json" /absolute/new-review-dir c201_start_project
```

Run from the repository root with the Engine Python environment and the existing verifier prerequisites on `PATH`. Supply absolute paths, a fresh evidence directory outside the checkout, the pinned Lean and verified C213 Canonical package, and exact Active carrier pins from the checkout under review. Specify one or more emitted module names or uniquely named checks; use `source-plan/plan.json` to find them.

1. **Source plan, no Lean:** verify exact Active pins, the existing entry import rule, and scheduled producers for literal Lean imports. Keep the emitted snapshots and diagnostics as evidence. A deferred generated input is reported as such, not replaced by a cached output.
2. **Parser cap:** run the existing 25-statement parser on the verifier’s actual emitted roster, including deferred emission, and bind the passing input digests to that source plan.
3. **Focused compile and export:** in a fresh directory, follow the selected entry through its dependent proofs and only their transitive dependencies plus the named Stage 1 exporter’s dependencies. Run the unchanged exporter and verify the ordered case IDs and current Active carrier digests. Keep the export, Lean logs, and review receipt in that directory.

The command stops at the first failing phase and reports its log path. The previously observed EP27 and EP28 import violations blocked the first phase until their corrected carriers became Active. There is no switch to skip import findings or include Drafts.

## Reproduce the advisory from the repository root

For a quick local scan, run:

```sh
formal=_anechoic_anechoic/ENGINE_STUDIO_C200/_SPEC/FORMAL_LEAN/programmatic-endpoints
python3 -B "$formal/static_endpoint_integrity.py"
python3 -B "$formal/test_static_endpoint_integrity.py" -v
```

For the same isolated run as the initial evidence, use the candidate's pinned Python 3.14.7 image, a read-only mount and no Lean on `PATH`. The timing harness also checks Lean discovery explicitly. The initial run took 0.250 s inside Python and 0.69 s including container startup.

```sh
formal=_anechoic_anechoic/ENGINE_STUDIO_C200/_SPEC/FORMAL_LEAN/programmatic-endpoints
image=python:3.14.7-slim@sha256:51dafde81dbdb6ebde285137a295cf18a47ca95234fe388a343719cb97305b3d
/usr/bin/time -p docker run --rm --pull=never --network=none --read-only \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" -w /repo \
  -e PATH=/no-lean -e LEAN=/no-lean/lean -e LEAN_PATH= "$image" \
  /usr/local/bin/python3 -B -c 'import runpy, shutil, sys, time; assert shutil.which("lean") is None; print(sys.version.split()[0], "Lean unavailable"); start = time.perf_counter(); path = sys.argv[1]; sys.path.insert(0, path.rsplit("/", 1)[0]); try_module = runpy.run_path(path); rc = try_module["main"](); print(f"Probe elapsed: {time.perf_counter() - start:.3f} s"); sys.exit(rc)' \
  "$formal/static_endpoint_integrity.py"

docker run --rm --pull=never --network=none --read-only --tmpfs /tmp \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" -w /repo \
  -e PATH=/no-lean -e LEAN=/no-lean/lean -e LEAN_PATH= "$image" \
  /usr/local/bin/python3 -B "$formal/test_static_endpoint_integrity.py" -v
```
