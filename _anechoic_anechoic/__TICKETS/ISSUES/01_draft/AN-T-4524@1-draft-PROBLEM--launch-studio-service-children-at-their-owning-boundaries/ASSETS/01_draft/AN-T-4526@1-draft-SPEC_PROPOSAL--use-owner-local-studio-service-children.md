---
atom_family: TKT
atom_id: AN-T-4526
container:
  atom: AN-T-4524
context:
  template: spec_proposal
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T16:33:37Z'
---

## Summary

Use owner-local process entries for the existing Studio service children

## Scope

[AN-T-4524](../../../AN-T-4524@1-draft-PROBLEM--launch-studio-service-children-at-their-owning-boundaries.md), three C201 service implementation import denials only. Use the existing owner obligations in `AN-S-5308@12`, `AN-S-5313@9`, `AN-S-5314@7`, `AN-S-5916@1`, and `AN-S-5928@1`. Existing `AN-S-5330@6`/`AN-S-5331@3` retain exact Project startup/teardown. C207's separate pending public-route change does not enter this proposal. Existing C207-to-C206 dependencies are unchanged; this slice neither claims nor adds a new prohibition on them.

## Proposal

C201 continues to supervise exactly one Backend and one MCP child, after ordinary correlated EP38 settlement. Replace the two invocations of the mixed C201 runner with the fixed private module targets `ENGINE_STUDIO_C200.API_BACKEND_C206._resident_entry` and `ENGINE_STUDIO_C200.MCP_C207._resident_entry`, respectively. Each uses `python -B -m <owner module> <listener fd>` with the same `pass_fds`, private environment, issued correlations and socket. C201 owns the listener setup, Backend-before-MCP health order, and cleanup; it must not import either service's implementation or load it by another mechanism. Remove the mixed runner instead of keeping a compatibility alias. Do not add a process, public command, import allowance, or runtime selector.

Each entry builds only its own service app and serves on the inherited socket, with the existing log settings. Retain the launch ID, health credential, and validation of the private tool-bridge port for both roles. C207 uses the existing C206 port, launch ID and health credential to construct its Backend probe. Leave MCP methods, endpoint paths, authentication, selected Project, tool catalog, Backend relay and file/query ownership unchanged. C201 observes one health settlement per admitted launch, never retries, and closes the owned bridge after reaping the child processes. A Backend failure prevents MCP launch; an MCP failure reaps MCP then Backend without settling a successful pair.

## Details

Check the exact two vectors at the C201 subprocess boundary, matching FD inheritance, unchanged environment contract with no credentials in argv or receipts, and single-attempt health/cleanup ordering on success and terminal failure. Verify that the three frozen denied imports disappear by owner, not by exclusion or dynamic import; no replacement denials, bypasses or checker changes. Hold that new owner-local entries are packaged until actual packaged execution establishes it. Retain the same native startup, local tool effects, packaged smoke and live canary acceptance on one immutable tested candidate. Frozen acceptance evidence does not inspect the child argument vector. Ready-based C217 fixtures are not a substitute for the shipped path.

This Draft specifies a narrow realization of existing owner obligations. It is not promotion, release acceptance, or approval to implement before independent Spec review.
