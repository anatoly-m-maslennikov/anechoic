---
atom_family: TKT
atom_id: AN-T-4533
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T18:32:51Z'
---

## Summary

Remove new MCP fixture import-boundary violations

## Claim

### Prose Claim

The isolated MCP selector and launcher slice passes configured Static, but
it introduces ten distinct Code Access findings, all at test or fixture
sites. Three older denials are removed by the owner-local launcher change.
The net count therefore rises from 754 to 761 Studio-local edges. Do not use
passing Static or the three repairs as evidence of import conformance.

## Evidence

- Accepted source `0bc9cd184a6fb5376ad741ce11a61534c946986d` and isolated
  MCP diagnostic `82f9c01c014c753d9101d1a8bc291182cfc52c97` ran the same
  configured Static profile; both report 203 tests and zero skips.
- `.anechoic_tmp/tickets/AN-T-4521/AN-T-4529/mcp-static-slice-policy-fixed/boundary-diagnostic-delta.json`
  identifies the ten added edges and three removed edges by file, import and
  exact denial rule. The new sites are
  C221 query delivery, C201 canary and smoke controls, C201 launch-map
  controls, and C207 host-folder transport controls. Three corresponding
  test-entry advisories are also new; Python Roots and Storage Imports
  identities did not change in this slice.

## Resolution criteria

Remove the newly denied fixture imports at their owner boundaries using
checked, supported access. Preserve every independent assertion for the
public selector, private request binding, in-process and real effects,
paired Projects, errors, and cleanup. Keep the exact public tool catalog,
configured check scope and severity, and separate report-only test-entry
accounting. Do not add broad permissions, new suppressions, diagnostic-only
indirection or false negatives to reduce counts. Reconcile the exact added
and removed findings on the repaired source.
