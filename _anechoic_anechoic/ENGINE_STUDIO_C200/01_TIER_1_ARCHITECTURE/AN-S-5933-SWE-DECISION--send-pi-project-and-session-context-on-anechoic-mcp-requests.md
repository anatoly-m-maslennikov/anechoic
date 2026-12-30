---
atom_family: SPEC
atom_id: AN-S-5933
container:
  component: C200
tier: 1
context:
  template: decision
  viewpoint: SWE
relations:
  IS_REPLACEMENT_FOR:
  - AN-S-5933@1
state:
  status: active
  version: 2
  updated_at: '2026-12-30T12:57:51+00:00'
---
## Summary

Send Pi project and session context on Anechoic MCP requests

## Decision

Keep existing Pi MCP registrations. For each Streamable HTTP MCP request to a configured URL containing `anechoic` (case-insensitive), set `project_folder` to Pi's current launch directory and `session_id` to Pi's actual session ID. Use `ctx.cwd` and `ctx.sessionManager.getSessionId()`. Do not infer a parent Project, register another server, or require launch variables.

## Details

Keep the configured scheme, host, port and path. The Studio `/anechoic/mcp` route takes exactly the two selectors and no public bearer; other matching servers keep their configured headers and unrelated query parameters. Studio refuses unadmitted folders. Do not attach selectors to OAuth or a redirect destination. Keep transport session IDs and nonmatching servers unchanged. Verify two real Pi sessions from different folders on the same configured endpoint.