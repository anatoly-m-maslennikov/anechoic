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
  status: draft
  version: 1
  updated_at: '2026-12-29T20:49:47+00:00'
---
## Summary

Send Pi project and session context on Anechoic MCP requests

## Decision

Register the Pi MCP server as `Anechoic` for the current Pi session. Use the operator-selected, admitted absolute host Project folder and the actual Pi session ID. Form the local endpoint as `/anechoic/mcp?project_folder=<encoded-folder>&session_id=<encoded-session>`; percent-encode both values. The two selectors belong in the registered URL, not in tool arguments or custom context headers.

## Details

A Pi session uses exactly its own selected Project and session ID. Do not choose a Project from Git ancestry or the working directory when the selected binding is absent; do not fall back to another Project or to `/mcp`. The public registration sends neither bearer credentials nor a Runtime instance ID. Leave protocol MCP session handling to the transport and keep private relay credentials at their existing owner boundary. This decision does not choose an installation scope or move the Codex hook.

Verify two distinct sessions bound to two separately admitted absolute host folders, including a folder with spaces and Unicode. Check initialization, tool listing and a Codemode `query_run` that returns the intended Project's result inline. An absent or mismatched selection must not run a tool in another Project. Verify against the installed replacement before recording cutover.
