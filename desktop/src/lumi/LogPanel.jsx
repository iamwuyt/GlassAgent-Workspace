import React, { memo, useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, X } from 'lucide-react';
import Lumi from './Lumi';
import LumiAsk from './LumiAsk';
import { isLive } from '../runs.mjs';
import { TIERS, clock, duration, endLabel, filterLog, stepLabel, stepRows, summarize, summaryText, took } from '../runLog.mjs';

/** Một dòng nhật ký. Dòng ngoài tầm nhìn được trình duyệt bỏ qua khi vẽ (content-visibility trong lumi.css). */
const Row = memo(function Row({ entry }) {
  const [open, setOpen] = useState(false);
  if (entry.kind === 'run') return <li className="lumi-log-run"><span>{clock(entry.ts)}</span> {entry.title}</li>;
  if (entry.kind === 'end') return <li className="lumi-log-end">{endLabel(entry)} lúc {clock(entry.ts)}</li>;
  return (
    <li className="lumi-log-step">
      <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <span className="lumi-log-meta">
          <span>#{entry.n} · {clock(entry.ts)}</span>
          <b className={`lumi-tier ${entry.status === 'error' ? 'error' : entry.tier}`}>{stepLabel(entry)}</b>
          <span>{took(entry.ms)}</span>
        </span>
        <span className="lumi-log-title">{entry.title}</span>
        <span className="lumi-log-more">Chi tiết <ChevronDown size={13} /></span>
      </button>
      {open && (
        <dl>
          {stepRows(entry).map(([name, value]) => <React.Fragment key={name}><dt>{name}</dt><dd>{value}</dd></React.Fragment>)}
        </dl>
      )}
    </li>
  );
});

function pauseReason(run) {
  if (run.status === 'waiting_approval') return [run.approval?.others ? 'Lumi hỏi lại' : 'Chờ bạn duyệt', run.approval?.others ? '' : run.approval?.description || ''];
  if (run.status === 'paused_quota') return [run.problem?.title || 'Chờ nguồn AI', 'Việc đang làm được giữ nguyên.'];
  return ['Bạn đã tạm dừng', 'Bấm Tiếp tục khi sẵn sàng.'];
}

export default function LogPanel({ title, entries, run, light, onClose, onResume, onStop, onDecide, onExport, onCopy }) {
  const [tier, setTier] = useState('all');
  const [now, setNow] = useState(Date.now());
  const listRef = useRef(null);
  const panelRef = useRef(null);
  const stick = useRef(true); // đang ở cuối danh sách thì bước mới tự kéo xuống theo
  const live = isLive(run) && run.mode === 'agent';
  const paused = live && run.status !== 'running';
  const rows = useMemo(() => filterLog(entries || [], tier), [entries, tier]);
  const sum = useMemo(() => summarize(entries || [], now, live), [entries, now, live]);
  const last = (entries || []).filter((e) => e.kind === 'step').pop();

  useEffect(() => {
    const back = document.activeElement;
    panelRef.current?.focus();
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => { window.removeEventListener('keydown', onKey); back?.focus?.(); };
  }, []);

  useEffect(() => {
    if (!live) return undefined;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [live]);

  useEffect(() => {
    if (stick.current && listRef.current) listRef.current.scrollTop = listRef.current.scrollHeight;
  }, [rows]);

  const [why, more] = paused ? pauseReason(run) : [];
  return (
    <div className="modal-overlay no-drag" onClick={onClose}>
      <section ref={panelRef} tabIndex={-1} className="lumi-log" role="dialog" aria-modal="true" aria-label="Nhật ký Agent" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <p>Nhật ký Agent</p>
            <h2>{title}{sum.steps ? ` (${sum.steps} bước)` : ''}</h2>
          </div>
          <button type="button" disabled={!sum.steps} onClick={onExport}>Xuất .JSON</button>
          <button type="button" disabled={!sum.steps} onClick={() => onCopy(summaryText(title, entries, Date.now(), live))}>Sao chép tóm tắt</button>
          <button type="button" className="lumi-log-x" aria-label="Đóng nhật ký" onClick={onClose}><X size={16} /></button>
        </header>
        {sum.steps > 0 && (
          <div className="lumi-log-bar">
            <div role="group" aria-label="Lọc theo tầng">
              <button type="button" aria-pressed={tier === 'all'} onClick={() => setTier('all')}>Tất cả ({sum.steps})</button>
              {TIERS.filter(([id]) => sum.tiers[id]).map(([id, name]) => (
                <button type="button" key={id} aria-pressed={tier === id} onClick={() => setTier(id)}>{name} ({sum.tiers[id]})</button>
              ))}
            </div>
            <span>Tổng thời gian: {duration(sum.ms)}</span>
          </div>
        )}
        {rows.length ? (
          <ol ref={listRef} onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40; }}>
            {rows.map((e) => <Row key={`${e.kind}-${e.ts}-${e.n || 0}`} entry={e} />)}
          </ol>
        ) : (
          <p className="lumi-log-none">{entries ? 'Chưa có bước nào. Khi Agent thao tác trên máy tính, từng bước sẽ hiện ở đây.' : 'Đang mở nhật ký...'}</p>
        )}
        {paused && (
          <footer>
            <Lumi size={40} mood={run.status === 'waiting_approval' ? 'ask' : 'pause'} light={light} />
            <div>
              <b>Đang tạm dừng tại bước {(last?.n || 0) + (run.status === 'waiting_approval' ? 1 : 0) || 1} ({why})</b>
              {more && <span>{more}</span>}
            </div>
            {run.approval?.others ? <LumiAsk approval={run.approval} onDecide={onDecide} size={0} /> : run.status === 'waiting_approval' ? (
              <>
                <button type="button" className="main" onClick={() => onDecide('allow_once')}>Cho phép</button>
                <button type="button" onClick={() => onDecide('deny')}>Từ chối</button>
              </>
            ) : <button type="button" className="main" onClick={onResume}>Tiếp tục</button>}
            <button type="button" onClick={onStop}>Dừng hẳn</button>
          </footer>
        )}
      </section>
    </div>
  );
}
