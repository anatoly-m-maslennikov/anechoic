import assert from 'node:assert/strict';
import test from 'node:test';

import { contextualFetch, isAnechoicUrl, projectMcpUrl } from '../context.mjs';

const folder = '/work/Projet é & notes';
const configured = 'http://localhost:28137/anechoic/mcp?root=old-folder&instance=old-instance';
const session = 'pi /a?';
const url = (cwd = folder, id = session, endpoint = configured) =>
  projectMcpUrl(endpoint, cwd, id, (path) => path);

test('uses the configured host, port and path with Pi’s current selectors', () => {
  const endpoint = url();
  assert.equal(endpoint, 'http://localhost:28137/anechoic/mcp?project_folder=%2Fwork%2FProjet%20%C3%A9%20%26%20notes&session_id=pi%20%2Fa%3F');
  assert.deepEqual([...new URL(endpoint).searchParams], [['project_folder', folder], ['session_id', session]]);
  const second = new URL(url('/work/Other', 'pi-other', 'https://mcp.anechoic.test:39285/custom?team=a&session_id=old'));
  assert.equal(second.origin, 'https://mcp.anechoic.test:39285');
  assert.equal(second.pathname, '/custom');
  assert.deepEqual([...second.searchParams], [['team', 'a'], ['project_folder', '/work/Other'], ['session_id', 'pi-other']]);
});

test('uses the canonical launch folder, not an inferred Git root or saved folder', () => {
  const endpoint = projectMcpUrl(configured, '/work/link/nested', session, () => '/work/actual/nested');
  assert.equal(new URL(endpoint).searchParams.get('project_folder'), '/work/actual/nested');
  for (const bad of [null, '', 'relative', '/bad\0path']) assert.throws(() => url(bad), /valid absolute/);
  for (const bad of [null, '', ' ', 'bad\nvalue']) assert.throws(() => url(folder, bad), /actual Pi session ID/);
  assert.throws(() => projectMcpUrl(configured, folder, session, () => { throw new Error('missing'); }), /Cannot resolve/);
});

test('matches Anechoic by URL, not port, server name, credentials or fragment', () => {
  for (const endpoint of [configured, 'https://anechoic.example/custom', 'https://a.example/mcp/ANECHOIC', 'https://a.example/mcp?product=anechoic']) {
    assert.equal(isAnechoicUrl(endpoint), true);
  }
  for (const endpoint of [undefined, 'sse:anechoic', 'http://localhost:28137/mcp', 'https://anechoic@other.example/mcp#anechoic']) {
    assert.equal(isAnechoicUrl(endpoint), false);
  }
});

test('adds selectors to each MCP request but not to auxiliary or OAuth requests', async () => {
  const endpoint = url();
  const calls = [];
  const send = async (target, init) => calls.push({ target: String(target), init });
  const dispatch = contextualFetch(configured, endpoint, send);
  const cases = [
    { method: 'POST', headers: { Accept: 'application/json, text/event-stream' } },
    { method: 'GET', headers: { Accept: 'text/event-stream' } },
    { method: 'DELETE', headers: { 'Mcp-Session-Id': 'opaque' } },
  ];
  for (const init of cases) await dispatch(new URL(configured), init);
  for (const [i, init] of cases.entries()) {
    assert.equal(calls[i].target, endpoint);
    assert.deepEqual(calls[i].init, { ...init, redirect: 'error' });
  }
  const oauth = 'http://localhost:28137/.well-known/oauth-protected-resource';
  await dispatch(oauth, { method: 'GET' });
  await dispatch(configured, { method: 'GET', headers: { Accept: 'application/json' } });
  assert.deepEqual(calls.slice(3).map(({ target }) => target), [oauth, configured]);
});
