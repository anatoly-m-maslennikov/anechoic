---
atom_family: TKT
atom_id: AN-T-4529
container:
  component: C14
priority: 1
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T17:19:17Z'
---

## Summary

Use Project root and client session ID for public Studio MCP

## Claim

### Prose Claim

The current public MCP connection requires an absolute runtime Project root,
Runtime instance UUID and bearer credential. The Operator requires only a
full absolute Project root folder and the caller's client session ID, and
made that change the first implementation priority of
[AN-T-4521](../../TASKS/in_work/AN-T-4521-EPIC--consolidate-studio-after-the-stage-1-release.md).
Remove the public instance parameter and bearer requirement; do not require
Pi or Codex to copy or refresh a Studio-issued binding credential.

## Evidence

- C201 issues the Project Runtime instance and bearer in its private startup
  session record. `ENGINE_STUDIO_C200/MCP_C207/decision_tools_http.py` forwards
  the public query and authorization header, and
  `ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/project_tool_http.py` currently
  requires `root` and `instance` plus the exact credential.
- Pi's existing `Anechoic` registration works but uses one fixed root,
  instance and bearer. It does not automatically select among Projects.
- `AN-S-5314@8` is the checked route move, not authority to remove the public
  credential. The checked `AN-S-5314@9` and `AN-S-5308@13` authorize the
  exact host-path selector and trusted startup mapping.
- The installed Stage 1 server returns all three released tools over both
  stateful MCP and `2026-07-28` stateless MCP. The first local implementation
  incorrectly refused stateless MCP. Preserve stateless per-request selection
  as well as stateful Project/session pinning; refuse a stateful transport
  ID on a stateless request. The installed read-only receipt is
  `installed-stateless-protocol.json` in the Issue evidence directory.

## Resolution criteria

At `/anechoic/mcp?project_folder=<absolute-project-folder>&session_id=<client-session-id>`,
prove actual MCP discovery and calls for two enabled Projects using those two
inputs only. Do not accept `root` as an alias or require a client bearer or
runtime instance field. Refuse absent, malformed, ambiguous and
unadmitted selection without guessing or forwarding to another Project.
Preserve the existing MCP transport, tool parameters, exact effects,
Project isolation and terminal settlement. A client session ID correlates
work; it is not a secret or authentication control. Keep trusted local
deployment and retain internal Runtime identities and private service
credentials where required. Update supported Pi/Codex setup and unchanged
release checks before declaring the new path qualified.
