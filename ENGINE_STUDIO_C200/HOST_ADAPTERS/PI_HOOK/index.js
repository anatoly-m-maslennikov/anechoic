import { createMcpExtension, getPackageDir } from '@earendil-works/pi-coding-agent';

import { contextualFetch, isAnechoicUrl, isStudioRoute, projectMcpUrl } from './context.mjs';
import { loadPiMcp } from './host-transport.mjs';

export default async function anechoicMcp(pi) {
  const host = await loadPiMcp(getPackageDir());
  let session;

  // Freeze the selectors for this MCP protocol session; Pi reconnects on a session switch.
  pi.on('session_start', (_event, ctx) => {
    session = { cwd: ctx.cwd, id: ctx.sessionManager.getSessionId() };
  });

  await createMcpExtension({
    createTransport(entry, cwd, authProvider) {
      const url = entry.config.url;
      if (!isAnechoicUrl(url)) return host.createDefaultTransport(entry, cwd, authProvider);
      if (!session || session.cwd !== cwd) throw new Error('Anechoic MCP requires the current Pi session');
      const selected = projectMcpUrl(url, session.cwd, session.id);
      const options = { url, fetch: contextualFetch(url, selected) };
      if (isStudioRoute(url)) return new host.StreamableHttpTransport(options);
      return new host.StreamableHttpTransport({
        ...options,
        headers: host.resolveHeadersOrThrow(entry.config.headers, `MCP server "${entry.name}"`),
        authProvider,
      });
    },
  })(pi);

  pi.on('session_shutdown', () => {
    session = undefined;
  });
}
