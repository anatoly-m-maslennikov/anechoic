---
atom_family: TKT
atom_id: AN-T-4536
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-30T13:05:48Z'
---

## Summary

Catch Linux Canon dependency failures before compilation

## Claim

### Prose Claim

Studio release qualification passed host preparation but failed late when Linux Canon loaded the Active Policy carrier parser and its isolated Python environment lacked `yaml`. A host pass did not establish Linux import viability.

## Evidence

- Frozen revision `2ec5acf5769727ffabe3e3e24a0d85f0c7528f2d`; `/private/tmp/anechoic-stage1-an-t-4521-2ec5acf576/build/linux-canon.log` records successful Model and Manifest compilation followed by `ModuleNotFoundError: No module named 'yaml'` from the native carrier reader.
- `linux-canon.exit` is 1. No image, smoke, or live canary ran. Production retained the original IID.

## Resolution criteria

Use the exact locked Linux preparation dependencies and the same Linux interpreter to verify Policy carrier loading before expensive Lean compilation. Missing or mismatched dependencies fail before that compile. Prove refusal and success with the same Active carrier and preserved Policy checks. Keep all release gates; no ambient dependency, package fallback, or production change.
