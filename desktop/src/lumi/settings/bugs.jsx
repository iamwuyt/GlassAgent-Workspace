import React, { useEffect, useRef, useState } from 'react';
import { ExternalLink, ImagePlus, X } from 'lucide-react';
import { api } from '../../services/api';
import { Choice, Fold, Group, Main, More, Page, Row, Small, Toggle } from './parts';

const MAX_IMAGES = 6;
const MAX_BYTES = 20 * 1024 * 1024;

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
    <Fold title="Nối kho góp ý, làm một lần" data-testid="bug-connect">
      <form className="set-form" onSubmit={save}>
        <ol className="set-steps">
          <li><a href={`https://github.com/new?name=${defaultRepo}&visibility=private`} target="_blank" rel="noreferrer">Tạo kho {defaultRepo}</a>, chọn <b>Private</b>.</li>
          <li><a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noreferrer">Tạo mã truy cập</a>: chọn <b>Only select repositories</b> và đúng kho đó, thêm quyền <b>Contents: Read and write</b>.</li>
          <li>Dán mã vào đây. Mã chỉ nằm trên các máy của bạn.</li>
        </ol>
        <input type="password" autoComplete="off" placeholder="github_pat_..." aria-label="Mã truy cập GitHub" value={token} onChange={(e) => setToken(e.target.value)} />
        <input placeholder="Tên kho" aria-label="Tên kho góp ý" value={repo} onChange={(e) => setRepo(e.target.value)} />
        {error && <p className="set-problem" role="alert">{error}</p>}
        <div className="set-line"><Small type="submit" disabled={busy || !token.trim()}>{busy ? 'Đang kiểm tra kho...' : 'Kiểm tra và lưu'}</Small></div>
      </form>
    </Fold>
  );
}

/** Viết mô tả, thêm ảnh, gửi thẳng lên kho góp ý riêng tư. */
export function BugPage({ title, lastSession, attempt, say }) {
  const [state, setState] = useState(null);
  const [kind, setKind] = useState('bug');
  const [text, setText] = useState('');
  const [images, setImages] = useState([]);
  const [withLog, setWithLog] = useState(false);
  const [busy, setBusy] = useState(false);
  const picker = useRef(null);
  useEffect(() => { attempt(async () => setState(await api.bugReport())); }, []);

  const addFiles = (files) => attempt(async () => {
    const found = [...files].filter((f) => f.type.startsWith('image/'));
    if (found.some((f) => f.size > MAX_BYTES)) throw new Error('Mỗi ảnh không quá 20 MB.');
    const read = await Promise.all(found.map(readImage));
    setImages((cur) => [...cur, ...read].slice(0, MAX_IMAGES));
    if (images.length + read.length > MAX_IMAGES) say(`Mỗi lần gửi tối đa ${MAX_IMAGES} ảnh.`);
  });
  async function send() {
    setBusy(true);
    await attempt(async () => {
      const next = await api.sendBugReport({ kind, text, images: images.map((i) => i.url), version: await appVersion(), session_id: withLog && lastSession ? lastSession.id : '' });
      setState(next);
      setText('');
      setImages([]);
      const held = next.waiting.find((w) => w.id === next.id);
      if (held) say(`Đã cất trên máy, chưa gửi được. ${held.error || 'Nối kho góp ý ở bên dưới là gửi ngay.'}`);
      else say('Đã gửi. Khi nào muốn sửa, bạn nhắn Claude xử lý phần góp ý nhé.', true);
    });
    setBusy(false);
  }
  const change = (call) => attempt(async () => setState(await call));

  return (
    <Page title={title}>
      <div
        className="set-form" data-testid="bug-card"
        onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); addFiles(e.clipboardData.files); } }}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => { e.preventDefault(); e.stopPropagation(); addFiles(e.dataTransfer.files); }}
      >
        <Choice label="Loại" showLabel={false} items={[['bug', 'Lỗi'], ['idea', 'Góp ý']]} value={kind} onPick={setKind} />
        <textarea rows={6} maxLength={8000} value={text} onChange={(e) => setText(e.target.value)} aria-label="Mô tả vấn đề" placeholder={kind === 'bug' ? 'Bạn đang làm gì, thấy gì sai?' : 'Bạn muốn thêm hay đổi điều gì?'} />
        <div className="bug-shots">
          {images.map((i) => (
            <span key={i.id}><img src={i.url} alt={i.name} /><button type="button" onClick={() => setImages((cur) => cur.filter((x) => x !== i))} aria-label={`Bỏ ảnh ${i.name}`}><X size={11} /></button></span>
          ))}
          {images.length < MAX_IMAGES && <button type="button" className="bug-add" onClick={() => picker.current.click()}><ImagePlus size={16} /> Thêm ảnh</button>}
          <input ref={picker} type="file" accept="image/*" multiple hidden data-testid="bug-files" onChange={(e) => { addFiles(e.target.files); e.target.value = ''; }} />
        </div>
        {images.length > 0 && <p className="set-empty">Nhớ che mật khẩu và số tài khoản trong ảnh.</p>}
        {lastSession && <Toggle name={`Kèm nhật ký: ${lastSession.title}`} checked={withLog} onChange={setWithLog} />}
        <div className="set-line end"><Main disabled={busy || !text.trim()} onClick={send}>{busy ? 'Đang gửi...' : 'Gửi'}</Main></div>
      </div>

      {state && (state.waiting.length > 0 || state.sent.length > 0) && (
        <Group title="Góp ý của bạn" data-testid="bug-list">
          {state.waiting.map((w) => (
            <Row key={w.id} dot="wait" name={w.title} sub={w.error} value="Chờ gửi">
              <More label={`Tùy chọn của ${w.title}`} items={[state.connected && ['Gửi lại', () => change(api.retryBugReports())], ['Bỏ', () => change(api.discardBugReport(w.id)), true]]} />
            </Row>
          ))}
          {state.sent.map((s) => (
            <Row key={s.id} dot="ok" name={s.title} value="Đã gửi"><a className="set-icon" href={s.url} target="_blank" rel="noreferrer" aria-label={`Xem ${s.title} trên GitHub`}><ExternalLink size={14} /></a></Row>
          ))}
        </Group>
      )}
      {state && !state.connected && <Connect defaultRepo={state.default_repo} onDone={(next) => { setState(next); say(`Đã nối kho ${next.repo}.`, true); }} />}
      {state?.connected && <Group><Row name="Kho góp ý" value={state.repo}><Small onClick={() => change(api.disconnectBugReport())}>Ngắt</Small></Row></Group>}
    </Page>
  );
}
