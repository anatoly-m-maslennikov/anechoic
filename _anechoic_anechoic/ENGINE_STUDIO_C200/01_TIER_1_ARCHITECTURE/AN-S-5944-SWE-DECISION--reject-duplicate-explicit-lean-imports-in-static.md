---
atom_family: SPEC
atom_id: AN-S-5944
container:
  component: C200
tier: 1
context:
  template: decision
  viewpoint: SWE
state:
  status: active
  version: 1
  updated_at: '2026-12-30T23:25:12+00:00'
---
## Summary

Reject duplicate explicit Lean imports in Static

## Decision

Compare explicit Lean imports by parsed module name and effective modifier flags in that header; implicit `Init`, shared imports across units, and direct imports also reachable transitively are not duplicates.
At generated header assembly keep the first identical import, preserving the order and modifiers of the rest. Do not rewrite authored inputs before checking them.

## Details

In configured Studio Static, use Lean header parsing to reject duplicate explicit imports in scoped authored modules, extracted Formal units and emitted headers. Report the unit and both locations; reject malformed headers without guessing.
Keep the existing statement-limit and release checks. Test duplicate imports, distinct modifiers, explicit and implicit `Init`, comments, and shared and transitive imports.