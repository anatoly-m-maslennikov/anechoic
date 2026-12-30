---
atom_family: TKT
atom_id: AN-T-4524
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T16:17:24Z'
---

## Summary

Launch Studio service children at their owning boundaries

## Claim

### Prose Claim

Stage 1 starts C206 and C207 in separate service children, but both use a
C201-owned Python runner that imports both service implementations. The
configured Code Access check rejects these sibling-layer imports. C201's
supervisor should retain its process ownership without becoming an in-process
consumer of either service implementation. This Issue is part of
[AN-T-4521](../../TASKS/in_work/AN-T-4521-EPIC--consolidate-studio-after-the-stage-1-release.md).

## Evidence

- Frozen Stage 1 Code Access receipt at revision
  `0bc9cd184a6fb5376ad741ce11a61534c946986d`, lines 306–308, reports
  `service_process.py:9–11`: C206 `create_app`, C207 `BackendProbe`, and C207
  `create_app`, each denied for sibling layer order.
- `ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/service_children.py` already owns
  process launch, listener inheritance, correlated health settlement and
  shutdown. `runtime_start__shared.py` binds it into the shipped startup path.
- Exact receipt and affected source locations are recorded in
  `.anechoic_tmp/tickets/AN-T-4521/AN-T-4524/service-child-evidence.md`.

## Resolution criteria

Check the C201, C206 and C207 owner contracts before implementation. Preserve
the same two children in the same order, the inherited listeners, exact health
correlation, selected-Project routing, existing tools and terminal cleanup.
Do not introduce a retry, a new public command or tool, a fallback runner, or
a wider import allowance. Reconcile the three denied import edges under the
same configured checks, and preserve native startup, packaged smoke and live
canary effects on the same tested image.
