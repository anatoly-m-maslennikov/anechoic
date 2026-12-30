---
atom_family: TKT
atom_id: AN-T-4537
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-30T15:41:57Z'
---

## Summary

Require the builder join at qualification smoke admission

## Claim

### Prose Claim

The assembled Studio qualification verifies the native/image join in the builder, but the one-command qualification has not yet bound that join to its smoke dispatch. Missing or mismatched join evidence can reach the synthetic smoke launcher even though the Active release Decision requires both passing current lanes.

## Evidence

The isolated freeze `069f2a7268ee61a4afc36f9ffd83cb1dd28cc59b` reproduced the problem in five deterministic controls. Evidence: `.anechoic_tmp/tickets/AN-T-4521/integration-5942-final.QCkQeG/final-integration-evidence.json`. No actual smoke, installation, or production effect occurred.

## Resolution criteria

Verify the builder’s exact invocation-bound native and image terminal evidence and canonical IID before the one-command smoke dispatch. Refuse missing, malformed, mismatched, and non-passing evidence without launching smoke. Preserve both lanes, all configured checks, live cleanup, and separate manual installation authorization.
