---
atom_family: SPEC
atom_id: AN-S-5942
container:
  component: C200
tier: 1
context:
  template: decision
  viewpoint: SWE
state:
  status: active
  version: 1
  updated_at: '2026-12-30T14:54:08+00:00'
---
## Summary

Measure and safeguard Studio qualification and production cutover

## Decision

Record secret-free monotonic starts before dispatch and terminal outcomes for preparation, gates, handoffs, smoke, live canary through verified cleanup, and receipt publication; report first failure, interruptions and explicit gaps, mark unknown spans unmeasured, and reconcile wall time by interval union. Keep the comparable 900-second measure as pre-smoke suite plus smoke plus live canary through verified cleanup, not a deadline.
Refuse a missing, malformed, stale or mismatched raw immutable IID as soon as the build mints it; verify image identity and bind the canonical handoff to the admitted raw receipt. During preparation, refuse known disposable DB directory or mode defects under the existing rule; verify access as soon as the actual runtime UID and exact mount mapping are established, and refuse launch if the binding remains unknown or the identity, mapping and permitted access are not verified against the final launch inputs; do not relax either rule.

## Details

Preserve the existing native/image overlap after the host pass and its prerequisites. Before smoke, require both passing terminal receipts bound to the same invocation, frozen inputs and exact case provenance or image IID; on failure refuse admission and verify owned-sibling teardown. Keep every configured qualification gate, same-IID smoke and live canary, and verified live cleanup; do not add parallel dispatch, skip checks or cache verdicts.
Require separate Operator authorization for manual cutover of the exact qualified IID to the selected production target without rebuilding or automatic installation. Require fresh production readback of the running IID, exact MCP tool set and selected Project declaration; measure fix-to-live from fix-ready through that readback on a comparable monotonic clock, including preparation, handoffs and waits, or report it unmeasured.