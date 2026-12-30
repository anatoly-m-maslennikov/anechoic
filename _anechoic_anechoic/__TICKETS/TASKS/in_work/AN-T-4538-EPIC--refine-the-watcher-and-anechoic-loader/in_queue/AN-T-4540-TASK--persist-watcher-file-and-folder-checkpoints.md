---
atom_family: TKT
atom_id: AN-T-4540
container:
  atom: AN-T-4538
priority: 2
context:
  template: task
  label: Task
state:
  status: in_queue
  version: 1
  updated_at: '2026-12-30T17:14:57Z'
---

## Summary

Persist watcher file and folder checkpoints

## Work

Store SHA-256 file bytes, trusted file-version tokens, and recursive folder digests. Commit checkpoint changes with the exact STG generation. Reuse only trusted unchanged evidence on warm start and detected loss. Use a full read when evidence is absent, foreign, or stale. Verify both file and folder digests, subtree retirement and recovery; leave periodic reconciliation deferred.
