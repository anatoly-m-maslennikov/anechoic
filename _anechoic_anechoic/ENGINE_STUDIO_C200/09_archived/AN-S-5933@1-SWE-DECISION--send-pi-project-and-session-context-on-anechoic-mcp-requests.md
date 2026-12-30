---
atom_family: SPEC
atom_id: AN-S-5933
container:
  component: C200
tier: 1
context:
  template: decision
  viewpoint: SWE
state:
  status: archived
  version: 1
  updated_at: '2026-12-30T09:40:55+00:00'
---
## Summary

Send Pi project and session context on Anechoic MCP requests

## Decision

Load the adapter globally in every Pi session. Register `Anechoic` only when that session has an explicit, admitted absolute host Project folder and its actual Pi session ID.
Use `/anechoic/mcp?project_folder=<encoded-folder>&session_id=<encoded-session>` on every Anechoic MCP request, including initialization and discovery. Percent-encode both values. They route requests; they do not authenticate or authorize them.

## Details

Refuse Anechoic registration or requests if that session’s binding is absent, unadmitted, or mismatched. Never infer a folder, reuse another session’s binding, or fall back to `/mcp`.
Keep selectors out of tool arguments and custom headers. Send no public bearer or Runtime instance ID; preserve protocol MCP sessions, private relay credentials, and other MCP servers. Leave Codex unchanged.
Before cutover, verify two installed Pi sessions against distinct admitted Projects, including a folder with spaces and Unicode. Check initialization, tool listing, inline Codemode `query_run` results, and refusal without cross-Project effects.