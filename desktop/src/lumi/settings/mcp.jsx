import React, { useEffect, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { api } from '../../services/api';
import { MCP_TEMPLATES, TIER_NAMES, configFor } from './mcpTemplates.mjs';
import { Choice, Dot, Empty, Group, Main, More, Page, Small } from './parts';

const DOT = { on: ['ok', 'Đã kết nối'], idle: ['ok', 'Sẵn sàng'], connecting: ['wait', 'Đang nối'], error: ['bad', 'Lỗi kết nối'], off: ['off', 'Đang tắt'] };
const KINDS = [...MCP_TEMPLATES.map((t) => [t.id, t.name]), ['paste', 'Dán cấu hình']];

function AddServer({ onAdd, onCancel }) {
  const [kind, setKind] = useState('files');
  const [text, setText] = useState('');
  const template = MCP_TEMPLATES.find((t) => t.id === kind);
  const pick = async () => { const dir = await window.glassElectron.pickFolder(); if (dir) setText(dir); };
  return (
    <form className="set-form" onSubmit={(e) => { e.preventDefault(); onAdd(configFor(kind, text)); }}>
      <Choice label="Mẫu máy chủ" showLabel={false} items={KINDS} value={kind} onPick={(id) => { setKind(id); setText(''); }} />
      {template ? (
        <div className="set-line">
          <input key={kind} className="grow" type={template.secret ? 'password' : 'text'} autoComplete="off" autoFocus aria-label={template.ask} placeholder={template.ask} value={text} onChange={(e) => setText(e.target.value)} />
          {template.folder && window.glassElectron?.pickFolder && <Small onClick={pick}>Chọn</Small>}
        </div>
      ) : <textarea rows={5} autoFocus aria-label="JSON của máy chủ MCP" placeholder={'{"mcpServers": {...}}'} value={text} onChange={(e) => setText(e.target.value)} />}
      <div className="set-line end"><Small onClick={onCancel}>Hủy</Small><Main type="submit" disabled={!text.trim()}>Kết nối</Main></div>
    </form>
  );
}

function Tool({ tool, onAsk }) {
  const mine = tool.raised || tool.tier === 'green'; // chỉ nâng được từ An toàn lên Cần duyệt, không hạ được công cụ khác
  return (
    <li title={tool.description}>
      <span>{tool.name}</span>
      {mine
        ? <Small aria-label={`${tool.name}: ${TIER_NAMES[tool.tier]}`} title={tool.raised ? 'Bấm để cho tự chạy' : 'Bấm để luôn hỏi trước'} onClick={() => onAsk(!tool.raised)}>{TIER_NAMES[tool.tier]}</Small>
        : <em>{TIER_NAMES[tool.tier]}</em>}
    </li>
  );
}

function Server({ server, open, onOpen, run, onTest }) {
  const [tone, label] = DOT[server.state];
  const count = server.state === 'connecting' ? 'Đang nối...' : server.tools.length ? `${server.tools.length} công cụ` : '';
  return (
    <div className="set-item" data-testid="mcp-server">
      <div className="set-row">
        <Dot tone={tone} label={label} />
        <button type="button" className="set-open" aria-expanded={open} onClick={onOpen}>
          <span className="set-name">{server.name}{server.error && <small>{server.error}</small>}</span>
          <span className="set-value">{count}</span><ChevronDown size={15} className="set-chev" />
        </button>
        <input type="checkbox" role="switch" className="set-switch" aria-label={`Bật ${server.name}`} checked={server.enabled} onChange={() => run(api.updateMcp(server.name, { enabled: !server.enabled }))} />
        <More label={`Tùy chọn của ${server.name}`} head={server.where} items={[server.enabled && ['Kiểm tra kết nối', onTest], ['Xóa', () => run(api.removeMcp(server.name)), true]]} />
      </div>
      {open && server.tools.length > 0 && (
        <ul className="set-tools">
          {server.tools.map((t) => <Tool key={t.name} tool={t} onAsk={(ask) => run(api.updateMcp(server.name, { tool: t.name, ask }))} />)}
        </ul>
      )}
    </div>
  );
}

export function McpPage({ title, back, onBack, attempt, say }) {
  const [servers, setServers] = useState(null);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState('');
  const take = (res) => { setServers(res.servers); if (res.problem) say(res.problem); return res; };
  const run = (call) => attempt(async () => take(await call));
  const waiting = servers?.some((s) => s.state === 'connecting');
  useEffect(() => { run(api.listMcp()); }, []);
  useEffect(() => {
    if (!waiting) return undefined;
    const t = setInterval(() => run(api.listMcp()), 1200);
    return () => clearInterval(t);
  }, [waiting]);
  const add = (config) => attempt(async () => { take(await api.addMcp(config)); setAdding(false); });
  const test = (s) => attempt(async () => {
    setServers((list) => list.map((x) => (x.name === s.name ? { ...x, state: 'connecting', error: '' } : x)));
    const res = take(await api.testMcp(s.name));
    if (res.ok) say(`${s.name} đã kết nối, có ${res.servers.find((x) => x.name === s.name).tools.length} công cụ.`, true);
  });
  return (
    <Page title={title} back={back} onBack={onBack} action={!adding && <Main onClick={() => setAdding(true)}>Thêm máy chủ</Main>}>
      {adding && <AddServer onAdd={add} onCancel={() => setAdding(false)} />}
      {servers && !servers.length && !adding && <Empty>Chưa nối máy chủ nào.</Empty>}
      <Group>
        {(servers || []).map((s) => <Server key={s.name} server={s} open={open === s.name} onOpen={() => setOpen(open === s.name ? '' : s.name)} run={run} onTest={() => test(s)} />)}
      </Group>
    </Page>
  );
}
