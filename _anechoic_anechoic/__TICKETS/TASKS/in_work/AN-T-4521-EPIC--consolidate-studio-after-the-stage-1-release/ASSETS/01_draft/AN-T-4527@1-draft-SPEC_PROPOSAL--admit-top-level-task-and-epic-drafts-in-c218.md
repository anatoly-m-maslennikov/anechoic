---
atom_family: TKT
atom_id: AN-T-4527
container:
  atom: AN-T-4521
context:
  template: spec_proposal
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T17:04:43Z'
---

## Summary

Admit top-level Task and Epic Drafts in C218

## Scope

First Ticket authoring slice of [AN-T-4521](../../../AN-T-4521-EPIC--consolidate-studio-after-the-stage-1-release.md): top-level Task and Epic Draft create and edit only, through EP29 `atom_lifecycle_create_update_atom` (`AN-S-5366@8`). No new tool, Ticket Current publication, copy/revise/status operation, Issue or Asset authoring, nested container, Config work, legacy route, or bypass of the Model. The remaining Epic deliverables are not accepted by this proposal.

## Proposal

For create, accept the existing Summary and content fields plus authored Header with `atom_family: TKT`, `container: {component: <admitted Component>}`, and `context: {template: task}` with optional `label: Task` or `label: Epic`. This slice may also carry the optional Model-admitted integer Priority; it does not grant edit authority for the Header. A missing label renders `TASK` but remains absent in the Header. Resolve the Component in the exact selected Project through the existing checked placement basis. Caller-provided identity, state, tier, viewpoint, parent Atom and other Header mutation are not part of this branch. Allocate the next free `<Project prefix>-T-N` against the selected filesystem's complete occupied histories for that namespace, including archived legacy Tickets; v1 is Draft. Do not rewrite existing IDs. Save exactly one Draft at the selected control root’s `__TICKETS/TASKS/01_draft/<id>@1-draft-<TASK|EPIC>--<summary-slug>.md` through the owner's guarded writer.

For edit, accept the existing edit selector with exact `<id>@<version>-draft`, exact last confirmed `expected_updated_at`, and Summary and/or content. Require the uniquely selected on-disk `TKT` `task` carrier from this exact top-level Draft branch. Revalidate its owner, Header identity, status, version, exact path, digest, marker and population under the existing guard. Keep identity, parentage, label, Priority, relations and version. Reuse the existing exact rename/companion effect if Summary changes its slug; refuse ambiguity or foreign placement. A no-op retains the marker. Return the exact confirmed `source` effect in the existing shape; use no database, Current publication or Model application as part of a Draft save.

The scoped C218 validator must validate this family's full carrier and admitted owner against the same shipped Canonical Model and required Task sections; selecting the branch must not weaken existing Specification or projection validators. The bound current C218 check rejects Ticket-family input before template validation. Do not route through the retained projection's deliberate Ticket exclusion, use a generic family mutation, or treat a parsed filename as Model eligibility. Keep the existing Specification selectors, errors and persisted effects unchanged.

## Details

Before implementation, check the exact scoped validator contract and a fully admitted Task Draft and Epic Draft fixture with a correct Header, label behavior, sections, role identity, and physical path. The published Model anchors and existing renderer controls under `.anechoic_tmp/tickets/AN-T-4521/AN-T-4521/` demonstrate `task` versus `issue` namespace, optional Label/Priority, and how the renderer derives the proposed names, **not** that the pair already admits the new family. Keep exact validator and directory-identity checks. Exercise real MCP saved effects with isolated fixture Projects and exact on-disk readback, duplicate and stale-marker refusal, preservation of history, no writes to a peer, and the existing Specification effect cases. Ticket copy/revise/status remain refused in this slice; do not infer first publication policy from a staged legacy Ticket.

The Proposal must be checked against `AN-S-5366@8` and the current compiled Model before an implementation or a successor governing Spec is adopted.
