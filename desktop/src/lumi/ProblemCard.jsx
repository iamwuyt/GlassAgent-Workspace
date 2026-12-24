import React, { useEffect, useState } from 'react';
import Lumi from './Lumi';

export const KEY_SOURCES = [
  ['groq', 'Groq'], ['gemini', 'Gemini'], ['openrouter', 'OpenRouter'], ['mistral', 'Mistral'],
  ['deepseek', 'DeepSeek'], ['openai', 'OpenAI'], ['anthropic', 'Claude'],
];

const left = (at, now) => {
  const s = Math.max(0, Math.ceil((at - now) / 1000));
  const two = (n) => String(n).padStart(2, '0');
  return `${two(Math.floor(s / 3600))}:${two(Math.floor(s / 60) % 60)}:${two(s % 60)}`;
};

/** Lumi báo lỗi nguồn AI: nói rõ chuyện gì xảy ra và luôn chỉ có một nút chính để đi tiếp. */
export default function ProblemCard({ problem, light, onSwitch, onRetry, onCheckKey, onLater }) {
  const { kind, provider, label, code, title, body, backup, paused, retrying, later } = problem;
  const [now, setNow] = useState(Date.now());
  const [keyOpen, setKeyOpen] = useState(kind === 'auth' || kind === 'no_key');
  const [source, setSource] = useState(KEY_SOURCES.some(([id]) => id === provider) ? provider : 'groq');
  const [key, setKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState('');
  const at = problem.auto_retry_at || problem.retry_at;

  useEffect(() => {
    if (!at) return undefined;
    setNow(Date.now());
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [at]);

  async function run(job) {
    setBusy(true);
    setNote('');
    try {
      setNote((await job()) || '');
    } catch (err) {
      setNote(err?.message || 'Chưa làm được, bạn thử lại nhé.');
    }
    setBusy(false);
  }

  const renewed = kind === 'quota' && at && at <= now;
  if (later) {
    return (
      <div className="lumi-problem-strip" role="status" data-testid="problem-strip">
        <span>{title}{kind === 'quota' && at && !renewed ? `, có lượt mới sau ${left(at, now)}` : ''}</span>
        <button type="button" onClick={() => onLater(false)}>Xử lý ngay</button>
      </div>
    );
  }

  const checkKey = () => run(() => onCheckKey(source, key.trim()));
  const retryText = paused ? 'Thử lại ngay' : 'Gửi lại';
  const main = keyOpen ? { text: busy ? 'Đang kiểm tra...' : 'Dùng key này', go: checkKey, off: !key.trim() }
    : backup && paused && !renewed ? { text: `Chuyển sang ${backup.label}`, title: backup.model, go: () => run(onSwitch) }
      : kind === 'quota' && !renewed ? { text: 'Nhập key khác', go: () => setKeyOpen(true) }
        : { text: retrying ? 'Đang thử lại...' : retryText, go: () => run(onRetry) };
  const canRetryToo = keyOpen ? kind !== 'no_key' : kind === 'quota' && !renewed && !backup;

  return (
    <section className={`lumi-problem ${kind}`} role="alert" aria-label={title} data-testid="problem-card">
      <Lumi size={56} light={light} mood={retrying ? 'think' : kind === 'auth' ? 'red_lock' : 'ask'} />
      <div className="lumi-problem-main">
        <h2 title={code || undefined}>{title}</h2>
        <p>{body}</p>
        <dl>
          {kind === 'quota' && <div><dt>Có lượt mới sau</dt><dd>{!at ? `${label} không cho biết` : renewed ? 'Đã có lượt mới' : left(at, now)}</dd></div>}
          {kind === 'network' && <div><dt>Tự thử lại sau</dt><dd>{retrying ? 'Đang thử...' : at ? left(at, now).slice(3) : 'Đã thử nhiều lần, chờ bạn bấm'}</dd></div>}
        </dl>
        {keyOpen && (
          <div className="lumi-problem-key">
            <select value={source} onChange={(e) => setSource(e.target.value)} aria-label="Hãng của key">
              {KEY_SOURCES.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
            <input
              type="password"
              value={key}
              autoComplete="off"
              spellCheck={false}
              placeholder="Dán API Key vào đây"
              aria-label="API Key mới"
              onChange={(e) => setKey(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && key.trim() && !busy) checkKey(); }}
            />
          </div>
        )}
        {note && <p className="lumi-problem-note" role="status">{note}</p>}
        <div className="lumi-problem-actions">
          <button type="button" className="main" title={main.title} disabled={busy || retrying || main.off} onClick={main.go}>{main.text}</button>
          {!keyOpen && kind === 'quota' && main.text !== 'Nhập key khác' && <button type="button" disabled={busy} onClick={() => setKeyOpen(true)}>Nhập key khác</button>}
          {canRetryToo && <button type="button" disabled={busy || retrying} onClick={() => run(onRetry)}>{retryText}</button>}
          <button type="button" onClick={() => onLater(true)}>{paused ? 'Để sau' : 'Đóng'}</button>
        </div>
      </div>
    </section>
  );
}
