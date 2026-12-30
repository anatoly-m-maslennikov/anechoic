---
atom_family: TKT
atom_id: AN-T-4528
container:
  atom: AN-T-4521
context:
  template: spec_proposal
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T17:10:40Z'
---

## Summary

Separate Linux Manifest compile and admission timing

## Scope

Timing-only diagnostic under [AN-T-4521](../../../AN-T-4521-EPIC--consolidate-studio-after-the-stage-1-release.md). The measured Linux Canon Model interval was 1,407.693 s; its 398 L3 compiled output timestamps span 1,325.273 s. Those timestamps interleave the synchronous child compiler and parent admission, so they do not identify which step to optimize. No optimization, cache, concurrency change, deferred Model application, or release-gate change is proposed.

## Proposal

In one isolated replay of the accepted Linux inputs, observe the existing L3 driver at `C213/lean_engine/run_manifest_batch.lean`. Measure two separate monotonic intervals for the existing callbacks: (1) `compile_manifest_module`, through completion and reading its child outcome; (2) `admit_compiled_manifest` on the compiled branch, through the existing exact parent decision. Count attempted/returned callback calls by stage, not inferred files. Keep distinct aggregate times and the enclosing Model elapsed; label foundation, dependency selection, final reassembly, and other work as outside these two measured intervals. Do not attribute the child interval solely to process startup.

Use a regular-file JSON sidecar in the Epic evidence directory, outside both the Model scratch tree and the package inventory. An independently hashed instrumented copy of the batch runner aggregates the timing counters in memory, then attempts one sidecar write after the normal batch response has been written. An unavailable clock or sidecar leaves the measurement unavailable; do not change compile/admit verdict, process exit, child order, response or child outcome receipts. Never send metrics to stdout/stderr, which the Python launcher captures for compiler failure diagnostics, and never add timings to the compiler request, response, decisions or published artifacts. No retry, fallback, shorter timeout, reduced roster, or parallel compilation. Keep the observation patch out of the released implementation.

## Details

Verify the accepted pinned compiler, prerequisites, exact 398-entry roster, unmodified materialized Lean sources and existing Canonical source receipt. Keep `run_manifest_batch.lean` in that materialized roster unmodified. In the disposable launcher only, substitute the separate reviewed instrumented copy for the one `lean --run` executable source argument of `_compile_manifest_batch`; keep its original runner identity for error reporting and keep child invocation, cwd, inputs and response paths unchanged. Record both source hashes, the exact observation diff, and the precise diagnostic launcher delta; do not present the instrumented source as the pinned original. Measure the full L3 path once and report actual counts by branch, monotonic units, sum bounds against enclosing wall time, nonnegative intervals, and exact output Model, Canonical source receipt and complete package-inventory byte parity. Before that replay, controlled success, refusal, and unavailable observation must preserve response content, ordering, diagnostics and original terminal status. Refuse if any pin or parity check would have to be weakened. Keep evidence in the Epic scratch folder. This measurement is not a passing release gate, a timing improvement, or permission to skip the next clean full release measurement.
