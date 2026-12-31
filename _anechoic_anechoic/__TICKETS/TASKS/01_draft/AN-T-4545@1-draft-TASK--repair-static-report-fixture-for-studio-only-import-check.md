---
atom_family: TKT
atom_id: AN-T-4545
container:
  component: C14
context:
  template: task
  label: Task
state:
  status: draft
  version: 1
  updated_at: '2026-12-30T23:57:10+00:00'
---
## Summary

Repair Static report fixture for Studio-only import check

## Task

Fix the no-Studio temporary report fixture that inherits the new Studio-only Lean import check without having its driver.

## Decomposition

Give that synthetic fixture its correct no-Studio configuration without changing the real Studio gate, its error severity, or Ready admission. Retain the failed boundary snapshot as invalid because the scratch source was edited after capture.

## Definition of Done

The report fixture passes unchanged assertions, the real configured Studio gate still rejects duplicate headers with both locations, and a fixed source snapshot passes unchanged configured Static with an outside-Git temporary directory.