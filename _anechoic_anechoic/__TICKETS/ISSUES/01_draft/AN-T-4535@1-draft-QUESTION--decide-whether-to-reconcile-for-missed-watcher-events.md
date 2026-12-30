---
atom_family: TKT
atom_id: AN-T-4535
container:
  component: C211
priority: 2
context:
  template: question
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T22:55:10Z'
---

## Summary

Decide whether to reconcile for missed watcher events

## Concern

Should the filewatcher periodically reconcile admitted ANECHOIC files to detect
changes for which it received no event, or reconcile only at startup and after
detected watcher failures?

## Details

Deferred. This decision does not block the loader and watcher work already agreed.

If periodic reconciliation is needed, reuse the same committed file and folder
checkpoint used for warm start and detected event loss. Check directory membership
and file versions; do not reopen unchanged bodies. Before choosing a cadence,
measure how long a missed event can leave STG stale and the cost of checking
metadata across admitted Projects. The implementation loader is out of scope.
