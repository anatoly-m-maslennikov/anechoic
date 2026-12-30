import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { mkdtemp, mkdir, realpath, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const pi = process.env.PI_HOOK_TEST_PI ?? 'pi';
const pkg = fileURLToPath(new URL('..', import.meta.url));
const available = spawnSync(pi, ['--version'], { encoding: 'utf8' }).status === 0;

function sendJson(reply, status, body, headers = {}) {
  reply.writeHead(status, { 'content-type': 'application/json', ...headers });
  reply.end(JSON.stringify(body));
}

async function startServer(t, folders) {
  const requests = [];
  const waiters = new Set();
  const server = createServer(async (request, reply) => {
    const url = new URL(request.url, 'http://127.0.0.1');
    let body = '';
    for await (const piece of request) body += piece;
    const message = body && JSON.parse(body);
    const record = { url, verb: request.method, method: message?.method, headers: request.headers };
    requests.push(record);
    for (const check of waiters) check(record);

    const project = url.searchParams.get('project_folder');
    const studio = url.pathname === '/anechoic/mcp' && folders.includes(project);
    const custom = url.pathname === '/fixture/ANECHOIC' && folders.includes(project);
    if (!studio && !custom && url.pathname !== '/other') {
      return sendJson(reply, 400, { error: 'invalid_project_target' });
    }
    if (request.method === 'GET') return reply.writeHead(405).end();
    if (request.method === 'DELETE') return reply.writeHead(200).end();
    if (message.id === undefined) return reply.writeHead(202).end();
    const result = message.method === 'initialize' ? {
      protocolVersion: message.params.protocolVersion,
      capabilities: { tools: {} }, serverInfo: { name: 'Pi hook fixture', version: '1' },
    } : { tools: [] };
    const protocolId = studio ? `mcp-${folders.indexOf(project)}` : 'mcp-other';
    return sendJson(reply, 200, { jsonrpc: '2.0', id: message.id, result }, { 'Mcp-Session-Id': protocolId });
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  t.after(() => { server.closeAllConnections(); server.close(); });
  const observed = (predicate) => new Promise((resolve) => {
    const match = requests.find(predicate);
    if (match) return resolve(match);
    const check = (entry) => {
      if (predicate(entry)) {
        waiters.delete(check);
        resolve(entry);
      }
    };
    waiters.add(check);
  });
  return { requests, observed, port: String(server.address().port) };
}

async function launchPi(t, agentDir, cwd, port) {
  await mkdir(agentDir, { recursive: true });
  await writeFile(join(agentDir, 'mcp.json'), JSON.stringify({ mcpServers: {
    StudioAlias: {
      url: `http://127.0.0.1:${port}/anechoic/mcp?project_folder=stale-folder&session_id=stale-id`,
      headers: { Authorization: 'Bearer must-not-send' },
    },
    Anechoic: { url: `http://127.0.0.1:${port}/other`, headers: { Authorization: 'Bearer fixture-other' } },
    Custom: { url: `http://127.0.0.1:${port}/fixture/ANECHOIC?team=a`, headers: { Authorization: 'Bearer fixture-custom' } },
  } }));
  const env = { ...process.env, PI_CODING_AGENT_DIR: agentDir };
  const installed = spawnSync(pi, ['install', pkg], { cwd, env, encoding: 'utf8', timeout: 5000 });
  assert.equal(installed.status, 0, installed.error?.message ?? installed.stderr);
  const child = spawn(pi, ['--mode', 'rpc', '--no-session', '--agent-dir', agentDir], {
    cwd, env, stdio: ['pipe', 'pipe', 'pipe'],
  });
  let errors = '';
  child.stderr.setEncoding('utf8').on('data', (text) => { errors += text; });
  t.after(() => { if (child.exitCode === null) child.kill(); });
  child.stdin.on('error', () => {});
  const lines = createInterface({ input: child.stdout });
  const state = new Promise((resolve, reject) => {
    child.once('error', reject);
    child.once('exit', (code) => reject(new Error(`Pi exited before getting state (${code}): ${errors}`)));
    lines.on('line', (line) => {
      try {
        const response = JSON.parse(line);
        if (response.id === 'state') {
          if (!response.success) reject(new Error(response.error));
          else resolve(response.data);
        }
      } catch { /* skip non-RPC output */ }
    });
  });
  child.stdin.write('{"type":"get_state","id":"state"}\n');
  return { state, errors: () => errors };
}

test('installed Pi sessions use their current folders and the same configured Studio port', { skip: !available, timeout: 20000 }, async (t) => {
  const temp = await mkdtemp(join(tmpdir(), 'anechoic-pi-hook-'));
  t.after(() => rm(temp, { recursive: true, force: true }));
  const base = await realpath(temp);
  const folders = [join(base, 'Project A é'), join(base, 'Project B')];
  for (const folder of folders) await mkdir(folder);
  const wire = await startServer(t, folders);
  const clients = await Promise.all(folders.map((folder, i) =>
    launchPi(t, join(base, `agent-${i}`), folder, wire.port)));
  const states = await Promise.all(clients.map(({ state }) => state));
  assert.notEqual(states[0].sessionId, states[1].sessionId);

  for (const [i, folder] of folders.entries()) {
    const seen = await Promise.race([
      wire.observed((r) => r.method === 'tools/list' && r.url.pathname === '/anechoic/mcp' && r.url.searchParams.get('project_folder') === folder),
      new Promise((_, reject) => {
        const timer = setTimeout(() => reject(new Error(`Studio discovery timed out: ${clients[i].errors()}`)), 8000);
        timer.unref();
      }),
    ]);
    const expected = [['project_folder', folder], ['session_id', states[i].sessionId]];
    assert.deepEqual([...seen.url.searchParams], expected);
    assert.equal(seen.headers['mcp-session-id'], `mcp-${i}`);
    const initialization = wire.requests.find((r) => r.method === 'initialize' && r.url.pathname === '/anechoic/mcp' && r.url.searchParams.get('project_folder') === folder);
    assert.deepEqual([...initialization.url.searchParams], expected);
    assert.equal(initialization.headers['mcp-session-id'], undefined);
    assert.equal(seen.headers.authorization, undefined);
    assert.equal(seen.headers['x-anechoic-project-root'], undefined);
    const custom = await wire.observed((r) => r.method === 'tools/list' && r.url.pathname === '/fixture/ANECHOIC' && r.url.searchParams.get('project_folder') === folder);
    assert.deepEqual([...custom.url.searchParams], [['team', 'a'], ...expected]);
    assert.equal(custom.headers.authorization, 'Bearer fixture-custom');
  }
  const unrelated = await wire.observed((r) => r.method === 'tools/list' && r.url.pathname === '/other');
  assert.equal(unrelated.headers.authorization, 'Bearer fixture-other');
  assert.equal(unrelated.url.search, '');

  const unadmitted = join(folders[0], 'nested-not-a-project');
  await mkdir(unadmitted);
  const refused = await launchPi(t, join(base, 'agent-refused'), unadmitted, wire.port);
  const refusedState = await refused.state;
  const denied = await wire.observed((r) => r.method === 'initialize' && r.url.pathname === '/anechoic/mcp' && r.url.searchParams.get('project_folder') === unadmitted);
  assert.equal(denied.url.searchParams.get('session_id'), refusedState.sessionId);
  assert.deepEqual(wire.requests.filter((r) => r.url.pathname === '/anechoic/mcp' && r.url.searchParams.get('session_id') === refusedState.sessionId).map((r) => r.method), ['initialize']);
});
