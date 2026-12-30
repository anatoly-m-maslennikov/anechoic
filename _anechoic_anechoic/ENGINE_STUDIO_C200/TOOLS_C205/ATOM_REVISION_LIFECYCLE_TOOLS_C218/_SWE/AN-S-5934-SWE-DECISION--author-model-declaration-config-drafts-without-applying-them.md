---
atom_family: SPEC
atom_id: AN-S-5934
container:
  component: C218
tier: 2
context:
  template: decision
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5934@1
state:
  status: active
  version: 2
  updated_at: '2026-12-30T09:00:08+00:00'
---
## Summary

Author Model Declaration Config Drafts without applying them

## Decision

Separate authoring a Model Declaration from applying it.

## Details

Use the scoped C00 Draft create and edit rules in EP29.
Validate against the currently selected Canonical Model.
A saved Draft neither applies Project Config nor switches the serving Model.
