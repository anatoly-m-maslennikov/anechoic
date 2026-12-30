---
atom_family: TKT
atom_id: AN-T-4523
container:
  atom: AN-T-4522
context:
  template: spec_proposal
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T16:06:33Z'
---

## Summary

Define the C209 database settlement interface consumed by C211

## Scope

[AN-T-4522](../../../AN-T-4522@1-draft-PROBLEM--repair-the-c211-database-settlement-import-boundary.md), first slice only: the three C209 outcome types used by the C211 `load_anechoic` entry. Governing inputs are `AN-S-5316@5` (C209), `AN-S-5318@8` (C211), and `AN-S-5352@6` (EP23). Context/grant construction, launcher and registration imports, C201 startup, database protocol, and broader code-access policy are not part of this slice.

## Proposal

Declare the existing `DatabaseCallError`, `DatabaseNotDispatched`, and `DatabaseOutcomeUnknown` types as outcomes of the C209 write interface used by C211. Keep their single definitions in a C209-owned entry and import those definitions directly from C211. Do not add a forwarding module, re-export, wildcard access grant, or new caller authority. The checked owner declaration must identify the exact entry and admit only the intended dependency. If the existing Package hierarchy cannot admit the defining entry without broadening access, refuse this proposal rather than weaken the rule.

Keep EP23 transaction order and replies unchanged. A correlated abort remains distinguishable from a write proven not dispatched; neither is an unknown settlement. `DatabaseOutcomeUnknown` still becomes `commit_outcome_unknown`. Retain only confirmed effects; do not write a compensating failed marker, advance the generation, or replay the attempt. Preserve the distinct committed-stage response when projection did not finish. Nothing in this proposal changes what the database may execute.

## Details

Before implementation, check the exact owner declaration, implementation package boundary, type definitions and all affected consumers. Reject an undeclared or broader consumer, and confirm the existing EP23 workflow maps each unchanged outcome to its existing effect and reply. The Active-only `review_active_formal.sh` `c211_load` review does not check this Draft or, by itself, validate a Python import declaration. Keep the existing generated EP23 cases and configured Static, real native and same-IID smoke/canary coverage; reconcile the three denied members against the same Code Access check. A shipped atomic-path lost reply was not witnessed by the accepted startup run, and the staging-only check cannot substitute for it. Any focused settlement evidence must preserve the existing release gates and their verdicts.

### Draft check — refused

The concrete checker candidate would keep the definitions at `C209/db_adapter__shared.py:93–112` and C211's existing direct import sites. Its three exact member selectors would name `C211` as the private consumer (not EP23), paired with exact C211 import selectors. The actual Studio Static input reader only lowers a whole literal JSON `Formal Access` section; these two owners use typed Lean contracts in that section. A second section with the same heading is refused. In an isolated matcher, adding an explicit export table for only the outcome members also removed an existing marker-based admission for an unrelated member. Neither replacing the typed contract nor silently revoking existing imports is acceptable. The diagnostic receipt is `.anechoic_tmp/tickets/AN-T-4521/AN-T-4522/check-access-projection.log`.

Do not implement this candidate. A successor requires a reviewed way to project an exact member interface from an owner declaration while preserving the typed access contract and all unrelated admissions and refusals. It must also pin a focused C211 atomic-path settlement check against the existing C209 result translation, including post-dispatch lost reply. This Asset does not amend or promote any governing Spec.
