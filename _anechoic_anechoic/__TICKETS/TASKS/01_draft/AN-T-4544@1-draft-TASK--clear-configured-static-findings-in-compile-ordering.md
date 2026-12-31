---
atom_family: TKT
atom_id: AN-T-4544
container:
  component: C14
context:
  template: task
  label: Task
state:
  status: draft
  version: 1
  updated_at: '2026-12-30T21:50:15+00:00'
---
## Summary

Clear configured Static findings in compile ordering

## Task

Fix the error-severity Ruff formatting and prose-comment findings from the isolated compile-order integration without changing behavior or checks.

## Decomposition

Use the unchanged Static receipt in `compile-order-regular-integrated.xQ84Qs/static/`. Format only the reported Python files as required and remove only the reported non-directive comments; preserve exact compile and admission ordering. Carry forward the existing compile-order authority without changing its scope.

## Definition of Done

A separate successor passes unchanged configured Static with no errors, and deterministic checks show the Python ASTs and governed test scope were preserved. Retain the exact source delta and gate receipt.