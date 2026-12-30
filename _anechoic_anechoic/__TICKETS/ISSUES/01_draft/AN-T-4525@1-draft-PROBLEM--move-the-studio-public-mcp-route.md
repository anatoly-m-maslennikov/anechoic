---
atom_family: TKT
atom_id: AN-T-4525
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T16:22:11Z'
---

## Summary

Move the Studio public MCP route to `/anechoic/mcp`

## Claim

### Prose Claim

Installed Stage 1 serves `/mcp`, and Pi's registration probe at
`http://127.0.0.1:7777/anechoic/mcp` returned HTTP 404. The Operator selected
`http://<ip>:<port>/anechoic/mcp` as the supported public endpoint under
[AN-T-4521](../../TASKS/in_work/AN-T-4521-EPIC--consolidate-studio-after-the-stage-1-release.md).
This is a public path move, not a change to the selected Project, transport,
tool catalog, runtime launch, or private relay.

## Evidence

- `ENGINE_STUDIO_C200/MCP_C207/service__shared.py` mounts GET, POST and DELETE
  at `/mcp`.
- Pi discovered the three existing Studio tools at `/mcp` using the issued
  `/project` binding. A bare `/mcp` URL was refused for lacking explicit
  Project selection, independently of the old `/anechoic/mcp` path's 404.
- `orbstack_mcp_smoke.py` and its test currently use `/mcp`. Client and release
  path references must be reconciled before the route changes.

## Resolution criteria

Check the MCP route and stage release contracts before implementation. Move
only the public MCP mount to `/anechoic/mcp`, with no fallback to `/mcp`.
Preserve GET/POST/DELETE, explicit Project binding and existing tool behavior.
Keep health and private backend routes unchanged. Update supported clients and
check the new route with Pi `Anechoic` discovery, one selected-Project
Codemode `query_run`, and the existing same-IID smoke and live canary checks.
Do not treat the local Pi registration to the current release as evidence that
the new route is installed.
