---
atom_family: TKT
atom_id: AN-T-4534
container:
  component: C14
priority: 2
context:
  template: problem
state:
  status: draft
  version: 1
  updated_at: '2026-12-29T18:47:16Z'
---

## Summary

Read the Studio MCP listener port from Runtime settings

## Claim

### Prose Claim

The C201 launcher selects enabled Projects from Global Runtime settings
but currently takes the MCP listener port from `--port`. The Operator
requires Engine Runtime to read the settings at startup and start MCP on
the configured port. The published host port is a separate deployment
mapping; using a settings value for the listener must not expose a new host
binding or change the public MCP URL path, Project selector or tool roster.

## Evidence

- `ENGINE_STUDIO_C200/ENGINE_RUNTIME_C201/runtime_start__shared.py` currently
  defaults `--port` to `8000` and passes it to service supervision. The MCP
  launch session receipt reports the actual listener port.
- `project_discovery.py` reads trusted Global Runtime settings before
  Project admission. Its current MCP settings are limited to the host
  folder associations.
- Installed OrbStack Stage 1 still publishes `8000/tcp` as
  `127.0.0.1:7777`. That setting is not an assignment of the internal port.

## Resolution criteria

Check the C201 Spec before implementation. Read exactly one top-level
`mcp_port` setting from the same startup settings snapshot used to admit
Projects. Use `7777` as the default only when the setting is absent;
refuse malformed values before Project admission. The installed Stage 1
container still listens internally on `8000` until a new release replaces it.
Accept settings ports `1`–`65535`. Disposable tests allocate a loopback port
in their fixture and pass its positive value explicitly. Do not retry a
failed bind on another port. Prove a real nondefault listener, the default,
invalid settings, and clean shutdown. Keep host publication loopback-only,
update the packaged launch and qualification consumers to forward to the
configured container listener, and verify actual container-port readback.
Do not start a release or change the installed binding for this change alone.
