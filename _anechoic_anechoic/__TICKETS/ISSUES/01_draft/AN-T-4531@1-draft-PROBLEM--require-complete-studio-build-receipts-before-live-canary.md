---
atom_family: TKT
atom_id: AN-T-4531
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T18:17:42Z'
---

## Summary

Require complete Studio build receipts before live canary

## Claim

### Prose Claim

The build fails if Linux prerequisites, C211 atomic parity, or Linux Canon
preparation fails. The standalone live-canary receipt validator nevertheless
admits an otherwise matching build and smoke receipt bundle when any of those
three gate receipts is missing, malformed, or records a nonzero status. A
one-command local qualification must not treat that weaker receipt check as
proof of every configured build gate. This failure was reproduced in a
disposable receipt fixture; it does not describe the installed Stage 1 image.

## Evidence

- Active release requirements `AN-S-4737@6` and `AN-S-3292@16` require the
  passing gate evidence, current generated cases, same immutable image, and
  verified cleanup before installation. Exact selected-MCP reads are retained
  in the Epic evidence directory.
- `ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/build_studio_candidate.sh` enforces
  `linux-prerequisites.exit`, `c211-atomic-parity.exit`, and `linux-canon.exit`.
  `ENGINE_RUNTIME_C201__tests/live_canary_receipts.py::verify_receipts` does
  not require them; the accepted Stage 1 release included all three explicitly.
- The actual receipt validator accepted all nine absent, nonzero, or malformed
  variants for those three files and refused the three equivalent
  `release-spec.exit` control variants. See `canary-build-receipt-gap.json` in
  `.anechoic_tmp/tickets/AN-T-4521/AN-T-4531/`. No live canary, write, or
  installation was started.

## Resolution criteria

After the MCP changes and renames, check the release qualification Spec and
require exact passing receipts for every configured build gate before live
canary admission. Exercise absent, nonzero, and malformed receipts for the
three omissions and a complete passing bundle. Preserve the existing
conditional Static Node requirement, case/provenance verification, immutable
IID, timing boundary, actual smoke/canary effects and cleanup, manual
installation, and terminal failure behavior. Do not change which checks run
or treat receipt presence as substitute evidence of execution and effects.
