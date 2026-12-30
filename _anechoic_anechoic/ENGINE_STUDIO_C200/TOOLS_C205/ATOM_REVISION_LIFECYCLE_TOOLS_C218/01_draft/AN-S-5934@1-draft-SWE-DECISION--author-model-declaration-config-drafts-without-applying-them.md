---
atom_family: SPEC
atom_id: AN-S-5934
container:
  component: C218
tier: 2
context:
  template: decision
  viewpoint: SWE
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T21:29:14+00:00'
---
## Summary

Author Model Declaration Config Drafts without applying them

## Decision

Propose a separate C218 authoring slice for direct creation and exact in-place editing of a Project Config Draft with the compiled Model-scope `model_declaration` Template. Resolve its Project Config Role and `PC` ID marker under the selected, shipped Canonical Model. The Header names `structure.container.component: C00` and the Template's admitted Viewpoint; the selected Project Declaration and control root, not the submitted Header or path, establish that owner. Do not admit other Config Templates, Config copy or revision, status changes, publication, application, or a Model switch in this slice. The Task/Epic-only EP29 Draft remains separate.

## Details

Place this carrier under the selected control root in `__PROJECT_CONFIG/01_draft`. Use the existing Draft Ref spelling, admitted Viewpoint leaf and Model Declaration token, for example `AN-PC-1000@1-draft-CONT-MODEL_DECLARATION--project-axiom.md` for a matching `ONT/CONT` Header and Summary. A fresh ID uses the selected Project namespace, and allocation considers physical `PC` files across statuses, including Archive. Keep historical Config IDs and paths intact; do not reinterpret or migrate historical `P` carriers. Reject ambiguous identities, collisions, foreign owner evidence and indirect paths. An edit uses the exact Draft Ref and `expected_updated_at`; it preserves the same ID, revision, owner and status and must not change or dispatch after a stale comparison.

Use C218's `DecisionBasis` and the paired scoped validator for the exact candidate and relevant inventory. Check the whole authored carrier as a Draft in the compiled Model scope. Do not substitute retained batch projection for the scoped check or treat this authoring verdict as Lean elaboration, Config application or publication. Do not bypass the existing Model warning or error policy. Keep the exact saved `source` and existing Specification reply and behavior; this Decision does not add a public tool or authorize cross-owner imports.

Under the C218 writer guard, verify the admitted root declaration, control path and destination bucket, the relevant same-ID history, occupancy, source bytes and marker, and the proposed exact file effect. Confirm only the settled Draft file at the expected path and version. A changed binding or uncertain effect never licenses retry, fallback or claiming success. Before activation, prove fresh and edited Config bytes through the ordinary MCP tools on a disposable Project; stale marker, foreign owner and collisions must refuse without changes. Also verify no Config Active row or application and unchanged Canonical Model basis and digest, with ordinary Specification effects preserved.
