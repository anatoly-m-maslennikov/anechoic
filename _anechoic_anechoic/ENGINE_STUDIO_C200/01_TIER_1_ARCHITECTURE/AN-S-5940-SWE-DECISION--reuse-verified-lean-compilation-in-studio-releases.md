---
atom_family: SPEC
atom_id: AN-S-5940
container:
  component: C200
tier: 1
context:
  template: decision
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5940@1
state:
  status: active
  version: 2
  updated_at: '2026-12-30T18:48:12+00:00'
---
## Summary

Reuse verified Lean compilation in Studio releases

## Decision

Reuse `.olean` and required companion artifacts only from `.anechoic_tmp/cache/olean/` under the explicitly selected, trusted host Project, or an Operator-approved equivalent inside that Project. Refuse symlink escapes and global, peer, frozen-source, or image storage. Version the binding schema and bind entries to the exact module, source, ordered transitive imports, generated inputs and generator, compiler settings and environment, Lean build, and platform; unknown inputs are ineligible.
Verify provenance and artifact bytes on every hit. Publish successful complete entries atomically; staging is private and conflicting writers cannot replace a verified entry. Missing, corrupt, or mismatched entries compile normally without masking compiler failure. Never cache verdicts or add a cache service.

## Details

Run ordered parent admission fresh. Preserve selected inputs, gate scope and severity, host effects, same-IID smoke and live canary, and verified cleanup. Compare checked outputs, outcomes and exact case-plan bytes against clean builds; test warm reuse across unrelated commits, selective misses, wrong toolchain or platform, unsafe paths, and interrupted or competing publication.
For matched cold, warm and changed-input runs, time the entire command from before preparation. Demonstrate a repeatable net gain after cache overhead before enabling reuse. Report hits and misses, monotonic stage times, first actionable refusal, full qualification and its separate 900-second comparison. Measure fix-to-live through verified serving IID after separately authorized installation, or record it as unmeasured. Scheduling changes are separate.