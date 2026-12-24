/** Máy chủ MCP hay dùng: người dùng chỉ điền một ô. `make` trả về [tên, cấu hình theo khung mcpServers]. */
const npx = (...args) => ({ command: 'npx', args: ['-y', ...args] });
const lastPart = (path) => path.split(/[\\/]/).filter(Boolean).pop() || path;

export const MCP_TEMPLATES = [
  { id: 'files', name: 'Tệp trong máy', ask: 'Thư mục được phép dùng', folder: true, make: (dir) => [`Tệp ${lastPart(dir)}`, npx('@modelcontextprotocol/server-filesystem', dir)] },
  { id: 'github', name: 'GitHub', ask: 'Mã truy cập GitHub', secret: true, make: (token) => ['GitHub', { type: 'http', url: 'https://api.githubcopilot.com/mcp/', headers: { Authorization: `Bearer ${token}` } }] },
  { id: 'notion', name: 'Notion', ask: 'Mã tích hợp Notion', secret: true, make: (token) => ['Notion', { ...npx('@notionhq/notion-mcp-server'), env: { NOTION_TOKEN: token } }] },
  { id: 'sqlite', name: 'SQLite', ask: 'Đường dẫn tệp cơ sở dữ liệu', make: (file) => [`SQLite ${lastPart(file)}`, npx('mcp-sqlite', file)] },
];

/** Nội dung gửi cho backend: khung mcpServers từ mẫu, hoặc đúng chữ người dùng dán vào. */
export function configFor(id, text) {
  const template = MCP_TEMPLATES.find((t) => t.id === id);
  if (!template) return text;
  const [name, server] = template.make(text.trim());
  return JSON.stringify({ mcpServers: { [name]: server } });
}

export const TIER_NAMES = { green: 'An toàn', orange: 'Cần duyệt', red: 'Khóa' };
