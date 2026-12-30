---
atom_family: TKT
atom_id: AN-T-4522
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T16:03:21Z'
---

## Summary

Repair the C211 database settlement import boundary

## Claim

### Prose Claim

The shipped C211 atomic loader imports database settlement types directly from
C209's defining module along a boundary rejected by configured Code Access.
The dependency is live in Stage 1 and must not be removed by deleting coverage
or changing what a confirmed, undispatched, or uncertain write means.
This Issue tracks the first import repair under
[AN-T-4521](../../TASKS/in_work/AN-T-4521-EPIC--consolidate-studio-after-the-stage-1-release.md).

## Evidence

- The accepted Stage 1 freeze `0bc9cd184a6fb5376ad741ce11a61534c946986d`
  reports five Code Access denials for `load_anechoic__shared.py:5` against
  C209 `db_adapter__shared`: `AdmissionContext`, `BatchAdmissionContext`,
  `DatabaseCallError`, `DatabaseNotDispatched`, and `DatabaseOutcomeUnknown`.
  Adjacent launcher/registration dependencies are reported separately.
- Packaged smoke verified the selected C211 startup route. Its success does
  not test a lost reply on the shipped atomic path. The current translation
  of an unknown write to `commit_outcome_unknown` retains confirmed effects
  and does not authorize compensation or replay.
- Detailed frozen receipt references and test limits:
  `.anechoic_tmp/tickets/AN-T-4521/AN-T-4522/C211-C209-ISSUE-EVIDENCE.md`.

## Resolution criteria

Check the C211/C209 owner contracts before changing code. Preserve correlated
C209 and C202 settlement and the distinction between not dispatched,
correlated abort, committed stage with incomplete projection, and unknown
write outcome. Verify the retained effects and no replay at the existing
owner boundaries. Reconcile these exact imports with the same configured
checks and attach the before/after owner evidence. Do not broaden an
allowlist, add a forwarding shim, or alter check scope or severity.
