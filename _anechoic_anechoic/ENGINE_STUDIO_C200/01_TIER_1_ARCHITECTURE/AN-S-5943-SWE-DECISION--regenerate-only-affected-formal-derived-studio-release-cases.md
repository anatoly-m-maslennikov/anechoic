---
atom_family: SPEC
atom_id: AN-S-5943
container:
  component: C200
tier: 1
context:
  template: decision
  viewpoint: SWE
state:
  status: active
  version: 1
  updated_at: '2026-12-30T18:48:32+00:00'
---
## Summary

Regenerate only affected Formal-derived Studio release cases

## Decision

Reuse verified case bytes only when complete producer inputs match: current Active authority, resolved providers, ordered transitive inputs, generator and configuration, toolchain, and fixtures. Regenerate changed and added cases; run the full family export if the affected set cannot be bounded.
Remove only cases absent from the current authoritative roster. Assemble in current roster order and independently admit the full plan against the frozen source, exact provenance and complete inventory before any runner starts. Share exact plan bytes, never verdicts.

## Details

Start in shadow mode with the real C211 atomic-load exporter. Preserve the native startup and MCP effect exporters, all configured gates, and fresh host, smoke, canary, and cleanup evidence. Do not change test semantics or assertions. Static case migration and full legacy runtime retirement remain Stage 2 work.
Match clean export bytes and admission results across unchanged inputs, provider and transitive edits, additions, deletions, reordering, and unknown inputs. Require measured generation savings after verification overhead; report the comparable 900-second suite and fix-to-live times separately.