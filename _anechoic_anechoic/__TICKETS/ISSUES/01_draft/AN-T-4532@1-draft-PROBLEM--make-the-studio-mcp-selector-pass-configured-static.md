---
atom_family: TKT
atom_id: AN-T-4532
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T18:25:36Z'
---

## Summary

Make the Studio MCP selector pass configured Static

## Claim

### Prose Claim

Configured Studio Static rejects the host-folder MCP selector slice. The
private C207 binding and one C201 fixture use unmodeled Python records.
C207 production and test files contain ordinary source comments. These are
new findings in the slice, not a reason to change the check configuration.

## Evidence

- Isolated MCP source snapshot `a3bada3cb2930ca76707ffd8670dcf38d09fa01f`:
  Static exited 1 with two red groups, `source_languages` and `prose_comments`.
- The checked files are `MCP_C207/project_selection.py`,
  `MCP_C207/public_transport.py`, `MCP_C207__tests/test_host_folder_transport.py`,
  and `ENGINE_RUNTIME_C201__tests/test_mcp_project_folders.py`.
- Active policy `AN-S-1913@19` requires strict Pydantic for confirmed
  structured Python records, including test models. `AN-S-5183@3` permits
  consumed directives rather than ordinary comments. Exact selected-MCP
  readbacks and the Static logs are retained under AN-T-4529 evidence.

## Resolution criteria

Correct the two records and remove only ordinary comments, without changing
binding values, admission, protocol sessions, private relay, error behavior,
or test coverage. Run the same configured Static checks with the same
severity and isolation. Preserve the stale findings that are not part of this
Issue for separate accounting. Do not install from the diagnostic snapshot.
