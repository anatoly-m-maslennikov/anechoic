import { execFileSync } from 'node:child_process';
import { realpathSync } from 'node:fs';

export const ROOT_HEADER = 'X-Anechoic-Project-Root';
export const SESSION_HEADER = 'X-Anechoic-Session-Id';

export function projectRoot(cwd) {
  const directory = realpathSync(cwd);
  try {
    const root = execFileSync('git', ['rev-parse', '--show-toplevel'], {
      cwd: directory,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
      timeout: 2_000,
    });
    return realpathSync(root.replace(/\r?\n$/, ''));
  } catch {
    return directory;
  }
}

export function isAnechoicEndpoint(endpoint) {
  const url = new URL(endpoint);
  return `${url.hostname}${url.pathname}${url.search}`.toLowerCase().includes('anechoic');
}

export function contextualFetch(endpoint, root, sessionId, send = globalThis.fetch) {
  const target = new URL(endpoint).href;
  if (!isAnechoicEndpoint(target)) return send;
  const encodedRoot = encodeURIComponent(root);

  return (input, init) => {
    if (new URL(input).href !== target) return send(input, init);
    const headers = new Headers(init?.headers);
    const accepts = headers.get('accept')?.split(',').map((part) => part.trim()) ?? [];
    const eventStream = accepts.includes('text/event-stream');
    const mcpRequest =
      (init?.method === 'POST' && eventStream && accepts.includes('application/json')) ||
      (init?.method === 'GET' && eventStream) ||
      (init?.method === 'DELETE' && headers.has('mcp-session-id'));
    if (!mcpRequest) return send(input, init); // e.g. OAuth discovery on the same URL

    headers.set(ROOT_HEADER, encodedRoot);
    headers.set(SESSION_HEADER, sessionId);
    // Fetch would otherwise forward custom headers across redirects.
    return send(input, { ...init, headers, redirect: 'error' });
  };
}
