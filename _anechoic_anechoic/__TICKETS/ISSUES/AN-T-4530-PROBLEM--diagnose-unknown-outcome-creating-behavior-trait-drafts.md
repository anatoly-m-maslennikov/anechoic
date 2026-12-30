---
atom_family: TKT
atom_id: AN-T-4530
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: active
  version: 1
  updated_at: '2026-12-29T17:51:20Z'
---

## Summary

Diagnose unknown outcome creating Behavior Trait drafts through Studio MCP

## Claim

### Prose Claim

On the selected Anechoic Project, Studio's `atom_lifecycle_create_update_atom`
returned `outcome_unknown` when asked to create a `SPEC` Draft with the
`behavior_trait` template under C200 (`SWE`). The request supplied `Claim`
prose and a fenced Lean `Formal Claim`. A Decision Draft succeeded through the
same tool and Project binding. The Behavior Trait failure blocked review and
promotion of the Pi hook's formal contract.

## Evidence

- Attempted summary: `Attach isolated Pi session context to Anechoic MCP requests`.
- A standalone version of the formal model compiled with Lean 4.31.0. That does
  not establish that Studio admitted the Atom or accepted its content.
- Both Tier 1 requests and a smaller Tier 2 request with a `FormalSpecBackend`
  import returned the same error. Latest exchange:
  `50db08159ba0485f94edd2ed9483a09e`; Studio trace:
  `95f65220327c4d06bdf22f3261b8a7a3`.
- A read-only lookup by summary returned no matching row, and no matching
  Draft carrier was found under the C200 Draft directory. Neither observation
  proves that the exchange was settled as a non-write.
- Control case: `AN-S-5933@1-draft`, the Pi session context Decision, was
  created successfully through the same MCP tool.

## Resolution criteria

Correlate the exchange and trace across C207, C206, C201, and the C218 owner to
recover or explain the terminal outcome. Add a regression that submits a valid
`behavior_trait` Draft through Studio MCP, verifies the returned exact
revision and carrier, and checks that a known validation rejection returns an
actionable error without writing. Keep `outcome_unknown` for genuinely
unsettled exchanges; document how to check for an existing effect before
retrying so a lost response does not lead to duplicate Drafts.
