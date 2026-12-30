import { findPackageJSON } from 'node:module';
import { dirname, join } from 'node:path';
import { pathToFileURL } from 'node:url';

function importFrom(root, path) {
  return import(pathToFileURL(join(root, path)).href);
}

// Pi 1.12 publishes createMcpExtension but not these stock implementations.
// Use the running host's copies, preserving regular config and transports.
export async function loadPiMcp(packageDir) {
  try {
    const manifest = findPackageJSON('@earendil-works/pi-mcp', pathToFileURL(join(packageDir, 'package.json')));
    if (!manifest) throw new Error('Missing host MCP package');
    const [{ createDefaultTransport }, { resolveHeadersOrThrow }, { StreamableHttpTransport }] =
      await Promise.all([
        importFrom(packageDir, 'dist/extensions/mcp/runtime.js'),
        importFrom(packageDir, 'dist/core/resolve-config-value.js'),
        importFrom(dirname(manifest), 'dist/index.js'),
      ]);
    if (![createDefaultTransport, resolveHeadersOrThrow, StreamableHttpTransport]
        .every((value) => typeof value === 'function')) {
      throw new Error('Missing stock MCP exports');
    }
    return { createDefaultTransport, resolveHeadersOrThrow, StreamableHttpTransport };
  } catch (cause) {
    throw new Error('The Anechoic Pi hook requires a compatible Node-based Pi installation (tested with 1.12)', { cause });
  }
}
