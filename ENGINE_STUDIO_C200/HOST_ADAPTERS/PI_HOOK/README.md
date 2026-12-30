# Anechoic Pi hook

Use the MCP server already configured in Pi. The hook matches Streamable HTTP URLs containing `anechoic` (case-insensitive), regardless of the server name. On every MCP request it sends `project_folder` from Pi’s launch directory (`ctx.cwd`) and `session_id` from Pi’s session manager. Other servers are untouched.

No new server registration, launch variables, fixed port, or per-project hook settings. The configured host, port, and path stay the same. The local Studio `/anechoic/mcp` route gets exactly the two selector fields and no public bearer; other matching URLs retain their configured headers and unrelated query parameters. OAuth and redirects do not receive the selectors.

## Use

After the global package is installed, run Pi normally from an admitted Project folder. Use `/reload` to pick up changes to the hook. A configured URL such as bare `/mcp` with no `anechoic` in it is not a match. The hook does not rewrite that path or start a server.

Tested with Node-based Pi 1.12.0 and Pi’s native MCP configuration. The package wraps the native transport factory; it cannot intercept another extension’s private MCP connections (including `pi-mcp-adapter`). Codex is unchanged, and the adapter is excluded from the Studio image build context.

## Verify

```sh
npm --prefix ENGINE_STUDIO_C200/HOST_ADAPTERS/PI_HOOK test
```

The smoke test installs into disposable Pi homes, uses the same configured MCP origin from different folders, and verifies the request selectors and unchanged unrelated servers. It does not deploy Studio or alter normal Pi MCP settings.
