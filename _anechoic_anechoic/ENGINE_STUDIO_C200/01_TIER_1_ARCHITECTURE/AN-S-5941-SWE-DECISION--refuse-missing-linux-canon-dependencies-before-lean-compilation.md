---
atom_family: SPEC
atom_id: AN-S-5941
container:
  component: C200
tier: 1
context:
  template: decision
  viewpoint: SWE
state:
  status: active
  version: 1
  updated_at: '2026-12-30T13:06:30+00:00'
---
## Summary

Refuse missing Linux Canon dependencies before Lean compilation

## Decision

Before compiling Lean, run the Active Policy source-admission check inside the same pinned Linux Python environment that will compile the Canon package.
Stage only required dependencies from the frozen lock for that Linux platform. Refuse an unavailable or mismatched dependency, or failed Policy admission, before starting the Lean Model build.

## Details

Prove early refusal with the dependency absent and success with the exact locked dependency and actual Active Policy source. Run normal Formal checks against that same source and environment.
Report the failing prerequisite and monotonic time to refusal; keep the existing release gates and prohibit fallback to ambient packages, host Python, or a previous gate verdict.