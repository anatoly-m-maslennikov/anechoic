import { realpathSync } from 'node:fs';
import { isAbsolute } from 'node:path';

const unsafeText = /[\p{Cc}\p{Cs}]/u;
const loopback = new Set(['127.0.0.1', 'localhost', '[::1]']);

function parseHttpUrl(value) {
  if (typeof value !== 'string') return undefined;
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url : undefined;
  } catch {
    return undefined;
  }
}

export function isAnechoicUrl(value) {
  const url = parseHttpUrl(value);
  return !!url && `${url.hostname}${url.pathname}${url.search}`.toLowerCase().includes('anechoic');
}

export function isStudioRoute(value) {
  const url = parseHttpUrl(value);
  return !!url && loopback.has(url.hostname) && url.pathname === '/anechoic/mcp';
}

function sessionFolder(cwd, canonicalize) {
  if (typeof cwd !== 'string' || !isAbsolute(cwd) || unsafeText.test(cwd)) {
    throw new Error('Pi did not provide a valid absolute Project folder');
  }
  try {
    return canonicalize(cwd);
  } catch {
    throw new Error('Cannot resolve the current Pi Project folder');
  }
}

export function projectMcpUrl(configuredUrl, cwd, sessionId, canonicalize = realpathSync) {
  const url = parseHttpUrl(configuredUrl);
  if (!url || !isAnechoicUrl(configuredUrl)) throw new Error('Expected a configured Anechoic MCP URL');
  if (typeof sessionId !== 'string' || !sessionId.trim() || unsafeText.test(sessionId)) {
    throw new Error('Expected the actual Pi session ID');
  }
  const folder = sessionFolder(cwd, canonicalize);
  if (isStudioRoute(configuredUrl)) url.search = ''; // Studio accepts exactly the two selectors.
  url.searchParams.delete('project_folder');
  url.searchParams.delete('session_id');
  const selectors = `project_folder=${encodeURIComponent(folder)}&session_id=${encodeURIComponent(sessionId)}`;
  url.search = url.search ? `${url.search}&${selectors}` : selectors;
  return url.href;
}

function isMcpRequest(init) {
  const headers = new Headers(init?.headers);
  const accept = (headers.get('accept') ?? '').toLowerCase();
  if (init?.method === 'POST') return accept.includes('application/json') && accept.includes('text/event-stream');
  if (init?.method === 'GET') return accept.includes('text/event-stream');
  return init?.method === 'DELETE' && headers.has('mcp-session-id');
}

export function contextualFetch(configuredUrl, selectedUrl, send = globalThis.fetch) {
  const original = parseHttpUrl(configuredUrl)?.href;
  return (input, init) => {
    // OAuth and other auxiliary requests never receive the project selectors.
    if (String(input) !== original || !isMcpRequest(init)) return send(input, init);
    // Do not forward local folder or session data to a redirect target.
    return send(selectedUrl, { ...init, redirect: 'error' });
  };
}
