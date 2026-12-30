---
atom_family: TKT
atom_id: AN-T-4538
container:
  component: C14
priority: 2
context:
  template: task
  label: Epic
state:
  status: in_work
  version: 1
  updated_at: '2026-12-30T17:14:57Z'
---

## Summary

Watcher and ANECHOIC loader refinements

## Task

Make C211 intake recover from source races without stalling the Project.
Persist trustworthy watcher checkpoint evidence and keep C211 writes limited
to STG. C201 coordinates separate C217 publication and records Ready only
after its matching receipt.

## Decomposition

- [AN-T-4539 — Isolate C211 capture failures and log settlement](AN-T-4538-EPIC--refine-the-watcher-and-anechoic-loader/in_queue/AN-T-4539-TASK--isolate-c211-capture-failures-and-log-settlement.md)
- [AN-T-4540 — Persist watcher file and folder checkpoints](AN-T-4538-EPIC--refine-the-watcher-and-anechoic-loader/in_queue/AN-T-4540-TASK--persist-watcher-file-and-folder-checkpoints.md)
- [AN-T-4541 — Stage raw Markdown and qualify the schema transition](AN-T-4538-EPIC--refine-the-watcher-and-anechoic-loader/in_queue/AN-T-4541-TASK--stage-raw-markdown-and-qualify-the-schema-transition.md)
- [AN-T-4542 — Separate Runtime readiness from loader staging](AN-T-4538-EPIC--refine-the-watcher-and-anechoic-loader/in_queue/AN-T-4542-TASK--separate-c201-startup-from-c211-staging-and-c217-publication.md)
- [AN-T-4543 — Qualify watcher and loader refinements end to end](AN-T-4538-EPIC--refine-the-watcher-and-anechoic-loader/in_queue/AN-T-4543-TASK--qualify-watcher-and-loader-refinements-end-to-end.md)

## Definition of Done

Review the coordinated specs, implement and test in `work/c211-watch-loader`,
and demonstrate that confirmed intake reaches INT and MRT through C217.
Preserve legacy components, user carrier history and the installed runtime.
Use Git checkpoints; no rollback copies or automatic production migration.
