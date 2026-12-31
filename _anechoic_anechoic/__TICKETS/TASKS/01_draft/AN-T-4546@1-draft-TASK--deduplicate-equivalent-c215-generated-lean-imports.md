---
atom_family: TKT
atom_id: AN-T-4546
container:
  component: C14
context:
  template: task
  label: Task
state:
  status: draft
  version: 1
  updated_at: '2026-12-31T00:21:15+00:00'
---
## Summary

Deduplicate equivalent C215 generated Lean imports

## Task

Fix the reproduced C215 owner and endpoint header duplication when one Formal section spells an import with an inline comment and another uses the same module without that comment.

## Decomposition

Use the runtime header fixture evidence and Active import Decision. Preserve first occurrence and distinct modifier semantics, and refuse duplicate authored declarations before any generated normalization. Respect the existing C215 compiler and package boundary.

## Definition of Done

Actual generated C215 owner and endpoint headers pass the real Lean parser check without normalizing a separate test copy. Authored duplicates still fail; distinct modifier semantics and existing compiler checks are preserved.