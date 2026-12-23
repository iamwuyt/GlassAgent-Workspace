import React, { useEffect, useRef, useState } from 'react';
import { Bug, ExternalLink, Github, ImagePlus, Loader2, Send, X } from 'lucide-react';
import { api } from '../services/api';

const MAX_IMAGES = 6;
const MAX_BYTES = 20 * 1024 * 1024;
const muted = { fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', lineHeight: 1.5 };

const readImage = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve({ id: `${file.name}-${file.lastModified}-${Math.random()}`, name: file.name || 'ảnh', url: String(reader.result) });
  reader.onerror = () => reject(new Error('Không đọc được ảnh này.'));
  reader.readAsDataURL(file);
});

async function appVersion() {
  const current = (await window.glassElectron?.updateInfo?.().catch(() => null))?.current;
  return current ? [current.run && `bản #${current.run}`, current.sha && String(current.sha).slice(0, 7)].filter(Boolean).join(' · ') : 'bản chạy thử';
}

/** Nối kho góp ý: tạo kho riêng tư, tạo mã truy cập chỉ cho kho đó, dán một lần. */
function Connect({ defaultRepo, onDone }) {
  const [token, setToken] = useState('');
  const [repo, setRepo] = useState(defaultRepo);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      onDone(await api.connectBugReport(token, repo));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }
  return (
    <form className="s-card" onSubmit={save} data-testid="bug-connect">
      <div className="bug-head"><Github size={14} /> Nối kho góp ý trên GitHub (làm một lần)</div>
      <ol className="bug-steps">
        <li><a href={`https://github.com/new?name=${defaultRepo}&visibility=private`} target="_blank" rel="noreferrer">Tạo kho {defaultRepo}</a>, nhớ chọn <b>Private</b> để không ai khác xem được ảnh.</li>
        <li><a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noreferrer">Tạo mã truy cập</a>: chọn <b>Only select repositories</b> và đúng kho vừa tạo, rồi thêm quyền <b>Contents: Read and write</b>.</li>
        <li>Dán mã vào đây. Mã chỉ nằm trên các máy của bạn.</li>
      </ol>
      <input className="s-input" type="password" autoComplete="off" placeholder="github_pat_..." aria-label="Mã truy cập GitHub" value={token} onChange={(e) => setToken(e.target.value)} />
      <input className="s-input" placeholder="Tên kho" aria-label="Tên kho góp ý" value={repo} onChange={(e) => setRepo(e.target.value)} />
      {error && <div className="bug-error" role="alert">{error}</div>}
      <button className="mini-btn peach bug-send" type="submit" disabled={busy || !token.trim()}>{busy ? 'Đang kiểm tra kho...' : 'Kiểm tra và lưu'}</button>
    </form>
  );
}

/** Cài đặt, trang Báo lỗi: viết mô tả, thêm ảnh, gửi thẳng lên kho góp ý riêng tư. */
export default function BugCard({ lastSession }) {
  const [state, setState] = useState(null);
  const [kind, setKind] = useState('bug');
  const [text, setText] = useState('');
  const [images, setImages] = useState([]);
  const [withLog, setWithLog] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null); // { ok, text }
  const picker = useRef(null);

  useEffect(() => {
    api.bugReport().then(setState).catch((err) => setNote({ text: err.message }));
  }, []);

  async function addFiles(files) {
    const found = [...files].filter((f) => f.type.startsWith('image/'));
    if (!found.length) return;
    if (found.some((f) => f.size > MAX_BYTES)) {
      setNote({ text: 'Mỗi ảnh không quá 20 MB.' });
      return;
    }
    try {
      const read = await Promise.all(found.map(readImage));
      setImages((cur) => [...cur, ...read].slice(0, MAX_IMAGES));
      setNote(images.length + read.length > MAX_IMAGES ? { text: `Mỗi lần gửi tối đa ${MAX_IMAGES} ảnh.` } : null);
    } catch (err) {
      setNote({ text: err.message });
    }
  }

  async function send() {
    setBusy(true);
    setNote(null);
    try {
      const next = await api.sendBugReport({
        kind, text, images: images.map((i) => i.url), version: await appVersion(), session_id: withLog && lastSession ? lastSession.id : '',
      });
      setState(next);
      setText('');
      setImages([]);
      const held = next.waiting.find((w) => w.id === next.id);
      setNote(held ? { text: `Đã cất trên máy, chưa gửi được. ${held.error || 'Nối kho góp ý ở bên dưới là mình gửi ngay.'}` } : { ok: true, text: 'Đã gửi. Khi nào muốn sửa, bạn nhắn Claude xử lý phần góp ý nhé.' });
    } catch (err) {
      setNote({ text: err.message });
    } finally {
      setBusy(false);
    }
  }

  const change = (call) => call.then(setState).catch((err) => setNote({ text: err.message }));

  return (
    <div className="bug-stack">
      <div
        className="s-card" data-testid="bug-card"
        onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); addFiles(e.clipboardData.files); } }}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); e.stopPropagation(); addFiles(e.dataTransfer.files); }}
      >
        <div className="bug-head"><Bug size={14} /> Báo lỗi hoặc góp ý</div>
        <div className="bug-kinds" role="group" aria-label="Loại">
          {[['bug', 'Lỗi'], ['idea', 'Góp ý']].map(([id, label]) => (
            <button key={id} type="button" className={`mini-btn ${kind === id ? 'peach' : ''}`} aria-pressed={kind === id} onClick={() => setKind(id)}>{label}</button>
          ))}
        </div>
        <textarea
          className="s-input" rows={5} maxLength={8000} value={text} onChange={(e) => setText(e.target.value)} aria-label="Mô tả vấn đề"
          placeholder={kind === 'bug' ? 'Bạn đang làm gì, thấy gì sai, và mong nó chạy thế nào?' : 'Bạn muốn thêm hay đổi điều gì?'}
        />
        <div className="bug-shots">
          {images.map((i) => (
            <span key={i.id}>
              <img src={i.url} alt={i.name} />
              <button type="button" onClick={() => setImages((cur) => cur.filter((x) => x !== i))} aria-label={`Bỏ ảnh ${i.name}`}><X size={11} /></button>
            </span>
          ))}
          {images.length < MAX_IMAGES && <button type="button" className="bug-add" onClick={() => picker.current.click()}><ImagePlus size={16} /> Thêm ảnh</button>}
          <input ref={picker} type="file" accept="image/*" multiple hidden data-testid="bug-files" onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }} />
        </div>
        <div style={muted}>Dán ảnh bằng Ctrl+V hoặc kéo thả vào đây cũng được. Che số tài khoản và mật khẩu trong ảnh trước khi gửi nhé.</div>
        {lastSession && (
          <label className="bug-log">
            <input type="checkbox" checked={withLog} onChange={(e) => setWithLog(e.target.checked)} /> Kèm nhật ký của việc gần nhất: {lastSession.title}
          </label>
        )}
        {note && <div className={note.ok ? 'bug-ok' : 'bug-error'} role={note.ok ? 'status' : 'alert'}>{note.text}</div>}
        <button className="mini-btn peach bug-send" type="button" disabled={busy || !text.trim()} onClick={send}>
          {busy ? <Loader2 size={13} className="spin-icon" /> : <Send size={13} />} {busy ? 'Đang gửi...' : 'Gửi'}
        </button>
      </div>

      {state && !state.connected && <Connect defaultRepo={state.default_repo} onDone={(next) => { setState(next); setNote({ ok: true, text: `Đã nối kho ${next.repo}.` }); }} />}

      {state && (state.connected || state.waiting.length > 0 || state.sent.length > 0) && (
        <div className="s-card" data-testid="bug-list">
          {state.waiting.map((w) => (
            <div key={w.id} className="bug-row">
              <span><b>Chờ gửi:</b> {w.title}{w.error && <small>{w.error}</small>}</span>
              <button type="button" className="mini-btn" onClick={() => change(api.discardBugReport(w.id))}>Bỏ</button>
            </div>
          ))}
          {state.connected && state.waiting.length > 0 && <button type="button" className="mini-btn" onClick={() => change(api.retryBugReports())}>Gửi lại ngay</button>}
          {state.sent.map((s) => (
            <div key={s.id} className="bug-row">
              <span><b>Đã gửi:</b> {s.title}</span>
              <a href={s.url} target="_blank" rel="noreferrer" aria-label={`Xem ${s.title} trên GitHub`}><ExternalLink size={13} /></a>
            </div>
          ))}
          {state.connected && (
            <div className="bug-row">
              <span style={muted}>Đang gửi vào kho riêng tư {state.repo}. Đồng bộ key với điện thoại là điện thoại gửi được luôn.</span>
              <button type="button" className="mini-btn" onClick={() => change(api.disconnectBugReport())}>Ngắt kho</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
