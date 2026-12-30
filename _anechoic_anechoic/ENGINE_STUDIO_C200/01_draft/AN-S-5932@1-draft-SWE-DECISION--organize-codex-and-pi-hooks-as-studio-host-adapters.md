---
atom_family: SPEC
atom_id: AN-S-5932
container:
  component: C200
tier: 1
context:
  template: decision
  viewpoint: SWE
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T20:53:59+00:00'
---
## Summary

Organize Codex and Pi hooks as Studio host adapters

## Decision

Use `ENGINE_STUDIO_C200/HOST_ADAPTERS/` as a source grouping, not a service or an executable. The proposed locations are `CODEX_HOOK/` and `PI_HOOK/`. If the Codex hook is moved, preserve component C49 and declare its new source ownership before changing consumers. Declare the Pi adapter separately before implementing it. This placement decision does not authorize the move or choose a global or project-local Pi installation.

## Details

Keep host adapters out of `MCP_C207`, `ENGINE_RUNTIME_C201`, and the Studio runtime image. The public MCP contract stays with Studio: `/anechoic/mcp` with only the URL-encoded full host `project_folder` and client `session_id`. The server resolves the admitted Project. Do not introduce bearer authorization, a public Runtime instance ID, context headers, or a legacy route as an adapter substitute. Keep the Pi registration and lifecycle behavior in its separate Decision, `AN-S-5933`.

Keep C65 responsible for opt-in setup, without making an adapter a way to start the legacy Runtime. If the C49 move is approved, verify that the installer selects exactly one hook at the new location in a disposable Codex home, preserves the current hook behavior, and leaves the runtime image free of both adapters. Check installed replacement and selected-Project behavior separately; a path rename is not client cutover.
