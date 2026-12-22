import React, { useEffect, useMemo, useState } from 'react';
import { Play, ChevronRight } from 'lucide-react';
import { api } from '../services/api';

// Tab Cài đặt > Quy trình có sẵn: 100 việc hằng ngày (backend/daily_playbooks.py).
const soft = { fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .74)', lineHeight: 1.5 };

// Bỏ dấu để gõ "gia vang" vẫn ra "Giá vàng".
function plain(s) {
  return String(s || '').toLowerCase().normalize('NFD').replace(/\p{M}+/gu, '').replace(/đ/g, 'd');
}

function runPrompt(pb, detail) {
  const cmd = `[Chạy quy trình đã lưu: ${pb.title}]`;
  return detail ? `${cmd}\nThông tin người dùng cung cấp: ${detail}` : cmd;
}

function DailyRow({ pb, onRun }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState('');
  const [missing, setMissing] = useState(false);

  function run() {
    const text = detail.trim();
    if (pb.ask && !text) {
      setOpen(true);
      setMissing(true);
      return;
    }
    onRun({ ...pb, run_prompt: runPrompt(pb, text) });
  }

  return (
    <div
      data-testid={pb.id}
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: 7,
        padding: '9px 12px',
        borderRadius: 12,
        background: 'rgb(var(--ink, 255 255 255) / 0.06)',
        border: '1px solid rgb(var(--ink, 255 255 255) / 0.12)',
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <button
          type="button"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          style={{
            display: 'flex', alignItems: 'center', gap: 7, flex: 1, minWidth: 0, padding: 0,
            background: 'none', border: 0, color: 'inherit', font: 'inherit', textAlign: 'left', cursor: 'pointer',
          }}
        >
          <ChevronRight size={14} style={{ flexShrink: 0, transform: open ? 'rotate(90deg)' : 'none' }} />
          <span style={{ fontWeight: 600, fontSize: 13 }}>{pb.title}</span>
          <span className={`agent-tag ${pb.preferred_mode === 'browser_cdp' ? 'mcp' : 'vision'}`}>
            {pb.preferred_mode === 'browser_cdp' ? 'Chrome' : 'Windows'}
          </span>
        </button>
        <button className="mini-btn peach" onClick={run} style={{ flexShrink: 0 }}>
          <Play size={12} /> Chạy
        </button>
      </div>
      {open && (
        <>
          <label style={{ display: 'flex', flexDirection: 'column', gap: 5, fontSize: 12 }}>
            <span style={missing && !detail.trim() ? { color: 'var(--p-fbbc94, #fbbc94)', fontWeight: 600 } : undefined}>
              {pb.ask || 'Thông tin thêm (không bắt buộc)'}
            </span>
            <input
              className="s-input"
              value={detail}
              placeholder={pb.example ? `Ví dụ: ${pb.example}` : ''}
              onChange={(e) => setDetail(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.nativeEvent.isComposing) run();
              }}
            />
          </label>
          <ol style={{ ...soft, margin: 0, paddingLeft: 18 }}>
            {pb.steps.map((st) => <li key={st}>{st}</li>)}
          </ol>
          {pb.fallback_notes && <div style={{ fontSize: 11, color: 'var(--p-fbbc94, #fbbc94)' }}>Dự phòng: {pb.fallback_notes}</div>}
        </>
      )}
    </div>
  );
}

export default function DailyPlaybooksCard({ onRun }) {
  const [groups, setGroups] = useState([]);
  const [active, setActive] = useState(0);
  const [find, setFind] = useState('');
  const [err, setErr] = useState('');

  useEffect(() => {
    let alive = true;
    api.listDailyPlaybooks()
      .then((r) => alive && setGroups(r.groups || []))
      .catch((e) => alive && setErr(e.message));
    return () => { alive = false; };
  }, []);

  const words = plain(find).split(/\s+/).filter(Boolean);
  const all = useMemo(() => groups.flatMap((g) => g.playbooks), [groups]);
  const list = words.length
    ? all.filter((pb) => {
      const text = plain(`${pb.title} ${pb.keywords.join(' ')}`);
      return words.every((w) => text.includes(w));
    })
    : groups[active]?.playbooks || [];

  return (
    <div className="s-card">
      <input
        className="s-input"
        placeholder={`Tìm trong ${all.length} quy trình...`}
        value={find}
        onChange={(e) => setFind(e.target.value)}
      />
      {!words.length && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
          {groups.map((g, i) => (
            <button
              key={g.name}
              className={`mini-btn ${i === active ? 'peach' : ''}`}
              aria-pressed={i === active}
              onClick={() => setActive(i)}
            >
              {g.name}
            </button>
          ))}
        </div>
      )}
      {err && <div style={{ ...soft, color: 'var(--p-fbbc94, #fbbc94)' }}>Không tải được danh sách: {err}</div>}
      {!err && words.length > 0 && !list.length && <div style={soft}>Không có quy trình nào khớp.</div>}
      {list.map((pb) => <DailyRow key={pb.id} pb={pb} onRun={onRun} />)}
    </div>
  );
}
