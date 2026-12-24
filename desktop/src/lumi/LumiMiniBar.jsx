import React, { useEffect, useRef, useState } from 'react';
import { Maximize2, Pause, Pin, Play, Square } from 'lucide-react';
import { clockText, isLive } from '../runs.mjs';
import Lumi from './Lumi';
import LumiAsk from './LumiAsk';
import { useMiniClock } from './LocalParts';

const FACE_KEY = 'glass.miniBarFace';

const FaceIcon = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" aria-hidden="true">
    <circle cx="12" cy="12" r="8.5" />
    <circle cx="9.2" cy="12" r="1.2" fill="currentColor" stroke="none" />
    <circle cx="14.8" cy="12" r="1.2" fill="currentColor" stroke="none" />
  </svg>
);

/** Đường sóng dưới thẻ: gợn khi đang chạy, gần như phẳng khi dừng. */
function Wave({ active, light }) {
  const ref = useRef(null);
  useEffect(() => {
    const cv = ref.current;
    const ctx = cv.getContext('2d');
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
    let raf = 0;
    const draw = (now) => {
      const { width: w, height: h } = cv;
      const t = still ? 0 : now / 1000;
      const amp = active ? h * 0.34 : h * 0.08;
      ctx.clearRect(0, 0, w, h);
      ctx.beginPath();
      for (let x = 0; x <= w; x += 4) {
        const u = x / w;
        ctx.lineTo(x, h / 2 + Math.sin(u * Math.PI) * (Math.sin(u * 13 - t * 2.4) + Math.sin(u * 7 + t * 1.1) * 0.4) * amp * 0.7);
      }
      const g = ctx.createLinearGradient(0, 0, w, 0);
      g.addColorStop(0, 'rgba(56,189,248,0)');
      g.addColorStop(0.2, light ? '#0ea5e9' : '#7dd3fc');
      g.addColorStop(0.55, '#f97316');
      g.addColorStop(1, 'rgba(251,146,60,0)');
      ctx.strokeStyle = g;
      ctx.lineWidth = 2.6;
      ctx.stroke();
      if (!still) raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [active, light]);
  return <canvas ref={ref} width={460} height={36} className="lumi-mini-wave" aria-hidden="true" />;
}

const SCAN = { tree: 'Đang đọc cây phần tử của trang', vision: 'Đang nhìn màn hình bằng ảnh chụp' };

/** Lumi đang nhìn vào đâu: vạch sáng quét qua các dòng, chỉ hiện đúng lúc agent đọc trang hoặc chụp màn hình. */
function Scan({ kind }) {
  return (
    <div className="lumi-mini-scan" role="status">
      <div aria-hidden="true"><i /><i /><i /><b /></div>
      <span>{SCAN[kind]}</span>
    </div>
  );
}

const STATE = {
  running: 'Lumi đang xử lý',
  waiting_approval: 'Cần xác nhận',
  paused_quota: 'Tạm dừng',
  paused_user: 'Tạm dừng',
};

/**
 * Mini-Bar nổi của giao diện Lumi. Bấm Lumi để thu về ORB hoặc mở lại thẻ; kéo viền vòng để di chuyển.
 * Cửa sổ tự co theo nội dung, nên phần trong suốt quanh Lumi không che các cửa sổ khác.
 */
export default function LumiMiniBar({ run, timers, note, orb, onOrb, look, light, mood, canPause, exiting, onDecision, onResumeQuota, onPause, onResume, onStop, onExpand }) {
  const [face, setFace] = useState(() => localStorage.getItem(FACE_KEY) !== 'off');
  const boxRef = useRef(null);
  const { status, approval, guard, steps } = run;
  const quota = approval ? null : run.problem?.paused ? { title: run.problem.title, body: run.problem.body } : run.quota ? { title: 'Nguồn AI đang tạm hết lượt', body: run.quota.message } : null;
  const paused = status === 'paused_user';
  const asking = Boolean(approval || quota || guard);
  const small = orb && !asking; // có việc cần hỏi thì luôn mở thẻ ra

  useEffect(() => {
    const el = boxRef.current;
    const fit = () => window.glassElectron?.resizePill?.(Math.ceil(el.offsetHeight), Math.ceil(el.offsetWidth));
    const ro = new ResizeObserver(fit);
    ro.observe(el);
    fit();
    return () => ro.disconnect();
  }, []);

  const toggleFace = () => setFace((v) => {
    localStorage.setItem(FACE_KEY, v ? 'off' : 'on');
    return !v;
  });

  const countdown = useMiniClock(timers);
  const idleClock = isLive(run) ? null : countdown; // Agent đang chạy thì đồng hồ là của Agent

  const title = idleClock ? idleClock.title : guard ? guard.title : approval ? STATE.waiting_approval : quota ? STATE.paused_quota : STATE[status] || (steps.length ? 'Đã xong việc' : 'Lumi sẵn sàng');
  const rows = steps.length ? steps.slice(asking ? -1 : -2) : [{ id: 'ready', title: 'Sẵn sàng nhận việc', desc: 'Bấm Lumi để thu nhỏ, kéo viền vòng để di chuyển.', done: true }];
  const time = idleClock ? idleClock.time : clockText(run.remaining);
  const size = small ? 104 : 136;

  return (
    <div ref={boxRef} className={`lumi-mini lumi-${look} ${light ? 'lumi-ink-dark' : 'lumi-ink-light'} ${small ? 'orb' : ''} ${exiting ? 'leaving' : ''}`} data-testid="lumi-mini">
      <div className="lumi-mini-box">
        <div className="lumi-mini-ring drag-region" style={{ width: size, height: size }}>
          <Lumi key={size} size={size} light={light} mood={mood} eyes={face ? 1 : 0} symbols={face} follow />
          <button type="button" className="no-drag" onClick={() => onOrb(!small)} title={small ? 'Mở thẻ chi tiết' : 'Thu nhỏ'} aria-label={small ? 'Mở thẻ chi tiết' : 'Thu nhỏ còn Lumi'} aria-expanded={!small}>
            {!face && time}
          </button>
        </div>
        {face && <span className="lumi-timer">{time}</span>}
        {!small && (
          <div className="lumi-mini-card">
            <div className="lumi-mini-head drag-region">
              <i className={asking ? 'ask' : status === 'running' ? 'on' : ''} />
              <strong>{title}</strong>
              <span className="no-drag">
                <button type="button" aria-pressed={face} onClick={toggleFace} title={face ? 'Chỉ hiện đồng hồ' : 'Hiện nét mặt Lumi'} aria-label="Nét mặt Lumi"><FaceIcon /></button>
                {canPause && !guard && (status === 'running' || paused) && (
                  <button type="button" onClick={paused ? onResume : onPause} title={paused ? 'Tiếp tục' : 'Tạm dừng'} aria-label={paused ? 'Tiếp tục' : 'Tạm dừng'}>
                    {paused ? <Play size={10} fill="currentColor" /> : <Pause size={10} fill="currentColor" />}
                  </button>
                )}
                <button type="button" onClick={onExpand} title="Mở lại cửa sổ GlassAgent" aria-label="Mở lại cửa sổ GlassAgent"><Maximize2 size={11} /></button>
                <button type="button" onClick={onStop} title="Dừng ngay (Ctrl+Alt+K)" aria-label="Dừng ngay"><Square size={9} fill="currentColor" /></button>
              </span>
            </div>
            {!asking && run.scan && <Scan kind={run.scan} />}
            {note && !asking && <p className="lumi-mini-note" title={note}><Pin size={11} /> {note}</p>}
            {!guard && rows.map((s) => (
              <div key={s.id} className={`lumi-mini-step ${s.done ? 'done' : ''}`}>
                <div><b>{s.title}</b><time>{s.stamp}</time></div>
                <p title={s.desc}>{s.desc}</p>
              </div>
            ))}
            {approval?.others && <LumiAsk approval={approval} onDecide={onDecision} size={0} />}
            {approval && !approval.others && (
              <div className="lumi-mini-ask">
                <p>{approval.description || 'Thao tác này cần bạn xác nhận.'}</p>
                <div>
                  <button type="button" className="main" onClick={() => onDecision('allow_once')}>Cho phép</button>
                  {approval.can_always !== false && <button type="button" onClick={() => onDecision('allow_always')}>Luôn phép</button>}
                  <button type="button" className="deny" onClick={() => onDecision('deny')}>Từ chối</button>
                </div>
              </div>
            )}
            {quota && (
              <div className="lumi-mini-ask">
                <p><b>{quota.title}.</b> {quota.body}</p>
                <div>
                  <button type="button" className="main" onClick={onResumeQuota}>Tiếp tục</button>
                  <button type="button" onClick={onExpand}>Đổi API Key</button>
                </div>
              </div>
            )}
            {guard && (
              <div className="lumi-mini-ask" data-testid="lumi-guard">
                <p>{guard.body}</p>
                <div>
                  <button type="button" className="main" onClick={onResume}>Tiếp tục</button>
                  <button type="button" onClick={onStop}>Dừng</button>
                </div>
              </div>
            )}
            {!asking && <Wave active={status === 'running'} light={light} />}
          </div>
        )}
      </div>
    </div>
  );
}
