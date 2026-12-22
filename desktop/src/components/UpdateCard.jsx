import React, { useEffect, useRef, useState } from 'react';
import { RefreshCw, Download, RotateCcw, CheckCircle2, Github } from 'lucide-react';

// Tab Cài đặt > Cập nhật: kiểm tra và tự cập nhật bản mới nhất trên GitHub (nhánh main).
const hintStyle = { fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .74)', lineHeight: 1.45 };
const BUSY = new Set(['download', 'verify', 'extract', 'apply', 'deps', 'build']);

function short(sha) {
  return sha ? String(sha).slice(0, 7) : '';
}

function fmtDate(iso) {
  if (!iso) return '';
  try {
    return new Date(iso).toLocaleString('vi-VN');
  } catch (_) {
    return iso;
  }
}

function versionLabel(v) {
  if (!v) return 'không rõ';
  const parts = [];
  if (v.run) parts.push(`bản #${v.run}`);
  if (v.sha) parts.push(short(v.sha));
  if (!parts.length) return 'không rõ';
  return parts.join(' · ');
}

export default function UpdateCard() {
  const el = typeof window !== 'undefined' ? window.glassElectron : null;
  const supported = Boolean(el && el.updateInfo);
  const [info, setInfo] = useState(null);
  const [check, setCheck] = useState(null);
  const [status, setStatus] = useState(null);
  const [err, setErr] = useState('');
  const [checking, setChecking] = useState(false);
  const mounted = useRef(true);

  async function doCheck() {
    if (!supported) return;
    setChecking(true);
    setErr('');
    const res = await el.updateCheck();
    if (!mounted.current) return;
    setChecking(false);
    if (res && res.ok) setCheck(res);
    else setErr((res && res.error) || 'Không kiểm tra được bản mới.');
  }

  useEffect(() => {
    mounted.current = true;
    if (!supported) return undefined;
    el.updateInfo().then((i) => {
      if (!mounted.current) return;
      setInfo(i);
      if (i && i.status && i.status.phase !== 'idle') setStatus(i.status);
      if (i && i.lastCheck) setCheck(i.lastCheck);
    });
    const off = el.onUpdateStatus((st) => mounted.current && setStatus(st));
    doCheck();
    return () => {
      mounted.current = false;
      if (off) off();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function runUpdate() {
    setErr('');
    setStatus({ phase: 'download', message: 'Đang bắt đầu…', percent: 0 });
    const res = await el.updateRun();
    if (!mounted.current) return;
    if (res && res.ok) setStatus(res.status);
    else {
      setErr((res && res.error) || 'Cập nhật thất bại.');
      setStatus(null);
    }
  }

  if (!supported) {
    return (
      <div className="s-card">
        <div style={hintStyle}>Tự cập nhật chỉ chạy trong app GlassAgent trên Windows (không chạy ở bản xem trước trên trình duyệt).</div>
      </div>
    );
  }

  const current = (check && check.current) || (info && info.current);
  const latest = check && check.latest;
  const phase = status && status.phase;
  const busy = BUSY.has(phase);
  const done = phase === 'done' || phase === 'ready';
  const packaged = current && current.mode === 'packaged';

  return (
    <>
      <div className="s-card">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
            <Github size={14} color="#FBBC94" /> Cập nhật từ GitHub
          </div>
          <span className={`agent-tag ${check && !check.hasUpdate ? 'vision' : ''}`}>
            {checking ? 'Đang kiểm tra…' : check ? (check.hasUpdate ? 'Có bản mới' : 'Đang dùng bản mới nhất') : 'Chưa kiểm tra'}
          </span>
        </div>

        {info && info.justUpdated && (
          <div style={{ fontSize: 12, color: 'var(--p-86efac, #86efac)', display: 'flex', gap: 6, alignItems: 'center' }}>
            <CheckCircle2 size={13} /> Đã cập nhật xong, đang chạy bản mới nhất ({versionLabel(info.justUpdated)}).
          </div>
        )}

        <div style={{ fontSize: 12, lineHeight: 1.6 }}>
          <div>
            Bản đang chạy: <b>{versionLabel(current)}</b>
            {current && current.builtAt ? ` · ${fmtDate(current.builtAt)}` : ''}
          </div>
          {latest && (
            <div>
              Bản mới nhất trên GitHub: <b>{versionLabel(latest)}</b>
              {latest.builtAt ? ` · ${fmtDate(latest.builtAt)}` : ''}
            </div>
          )}
          <div style={hintStyle}>
            Cách cập nhật: {packaged ? 'tải bộ cài .exe mới (CI tự đóng gói từ nhánh main), cài khi tắt app' : 'tải mã nguồn mới nhất nhánh main, chép đè và build lại giao diện'}.
            Key API, lịch sử chat và cài đặt được giữ nguyên.
          </div>
        </div>

        {check && check.hasUpdate && check.changes && check.changes.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 3, maxHeight: 180, overflowY: 'auto' }}>
            <div style={{ fontSize: 12, fontWeight: 600 }}>Thay đổi mới:</div>
            {check.changes.map((c) => (
              <div key={c.sha + c.title} style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .86)' }}>
                • {c.title} <span style={{ color: 'rgb(var(--ink, 255 255 255) / .55)' }}>({c.sha})</span>
              </div>
            ))}
          </div>
        )}

        {status && status.message && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <div style={{ fontSize: 12, color: phase === 'error' ? 'var(--p-fb7185, #fb7185)' : done ? 'var(--p-86efac, #86efac)' : 'var(--p-7dd3fc, #7dd3fc)' }}>{status.message}</div>
            {busy && (
              <div style={{ height: 5, borderRadius: 4, background: 'rgb(var(--ink, 255 255 255) / .15)', overflow: 'hidden' }}>
                <div style={{ width: `${Math.max(4, status.percent || 0)}%`, height: '100%', background: '#7dd3fc', transition: 'width .3s' }} />
              </div>
            )}
          </div>
        )}
        {err && <div style={{ fontSize: 12, color: 'var(--p-fb7185, #fb7185)' }}>{err}</div>}

        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <button className="mini-btn" onClick={doCheck} disabled={checking || busy}>
            <RefreshCw size={12} /> Kiểm tra bản mới
          </button>
          {!done && (
            <button className="mini-btn" onClick={runUpdate} disabled={busy || checking || !(check && check.hasUpdate)}>
              <Download size={12} /> {busy ? 'Đang cập nhật…' : 'Cập nhật ngay'}
            </button>
          )}
          {done && (
            <button className="mini-btn" onClick={() => el.updateRestart()}>
              <RotateCcw size={12} /> {packaged ? 'Khởi động lại để cài' : 'Khởi động lại'}
            </button>
          )}
        </div>
      </div>
    </>
  );
}
