/* Atro MCP 測試共用：找真 MCP SDK（@modelcontextprotocol/sdk，CJS），連上 desktop/mcp_server.js。SDK 不在就退回 null（呼叫端標「未用真 SDK」）。 */
const fs = require('fs'), path = require('path'), os = require('os');
function findSdk() {
  const c = [process.env.ATRO_MCP_SDK]; const npx = path.join(os.homedir(), '.npm', '_npx');
  try { for (const d of fs.readdirSync(npx)) c.push(path.join(npx, d, 'node_modules', '@modelcontextprotocol', 'sdk')); } catch (e) {}
  c.push(path.join(__dirname, '..', 'desktop', 'node_modules', '@modelcontextprotocol', 'sdk'));
  return c.find(p => p && fs.existsSync(path.join(p, 'dist', 'cjs', 'client', 'index.js'))) || '';
}
async function connect(env) {
  const sdk = findSdk(); if (!sdk) return null;
  const { Client } = require(path.join(sdk, 'dist/cjs/client/index.js')), { StdioClientTransport } = require(path.join(sdk, 'dist/cjs/client/stdio.js'));
  const tr = new StdioClientTransport({ command: process.execPath, args: [path.join(__dirname, '..', 'desktop', 'mcp_server.js')], env: Object.assign({}, process.env, env), stderr: 'pipe' });
  const client = new Client({ name: 'atro-test', version: '1' }, { capabilities: {} }); await client.connect(tr);
  return { client, close: () => client.close(), sdk, version: JSON.parse(fs.readFileSync(path.join(sdk, 'package.json'), 'utf8')).version };
}
const txt = r => { const t = (r.content || []).find(x => x.type === 'text'); try { return JSON.parse(t.text); } catch (e) { return { raw: t && t.text }; } };
module.exports = { findSdk, connect, txt };
