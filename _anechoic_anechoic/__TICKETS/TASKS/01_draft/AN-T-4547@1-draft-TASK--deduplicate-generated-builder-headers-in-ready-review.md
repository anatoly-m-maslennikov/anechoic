---
atom_family: TKT
atom_id: AN-T-4547
container:
  component: C14
context:
  template: task
  label: Task
state:
  status: draft
  version: 1
  updated_at: '2026-12-31T00:40:33+00:00'
---
## Summary

Deduplicate generated builder headers in Ready review

## Task

Repair the duplicate public import of SolutionImports generated for the Architecture builder in the coherent historical Ready review fixture.

## Decomposition

Keep the exact admission rules and authored-input checks. Compare parsed generated import identity and keep its first occurrence at the shared builder emission seam. Validate using the unchanged coherent four-pair fixture, not the live roster with retired predecessors.

## Definition of Done

The configured parser rejects an authored duplicate and accepts the emitted Ready builder header with one copy of the import. Preserve distinct modifiers and verify the complete fixture Ready header roster without waiving current admission.