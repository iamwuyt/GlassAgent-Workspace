import test from 'node:test';
import assert from 'node:assert/strict';
import { MCP_TEMPLATES, configFor } from '../src/lumi/settings/mcpTemplates.mjs';

test('Mỗi mẫu cho ra đúng khung mcpServers', () => {
  const read = (id, text) => Object.entries(JSON.parse(configFor(id, text)).mcpServers)[0];
  assert.deepEqual(read('files', ' C:\\Users\\Quyt\\Tài liệu '), ['Tệp Tài liệu', { command: 'npx', args: ['-y', '@modelcontextprotocol/server-filesystem', 'C:\\Users\\Quyt\\Tài liệu'] }]);
  assert.equal(read('github', 'ghp_x')[1].headers.Authorization, 'Bearer ghp_x');
  assert.deepEqual(read('notion', 'ntn_x')[1].env, { NOTION_TOKEN: 'ntn_x' });
  assert.equal(read('sqlite', 'D:/a/kho.db')[0], 'SQLite kho.db');
  assert.equal(configFor('paste', '{"a": 1}'), '{"a": 1}');
  assert.equal(new Set(MCP_TEMPLATES.map((t) => t.id)).size, 4);
});
