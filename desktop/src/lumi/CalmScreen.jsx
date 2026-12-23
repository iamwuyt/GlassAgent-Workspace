import React, { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import { BREATH_ROUNDS, breathAt, workoutAt } from './calm.mjs';
import { sound } from './sound';

const pad = (n) => String(n).padStart(2, '0');
const DAYS = ['Chủ nhật', 'Thứ hai', 'Thứ ba', 'Thứ tư', 'Thứ năm', 'Thứ sáu', 'Thứ bảy'];

function Clock() {
  const [now, setNow] = useState(new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 250);
    return () => clearInterval(id);
  }, []);
  return (
    <div className="lumi-calm-clock">
      <time>{pad(now.getHours())}:{pad(now.getMinutes())}<small>{pad(now.getSeconds())}</small></time>
      <p>{DAYS[now.getDay()]}, {now.getDate()}/{now.getMonth() + 1}/{now.getFullYear()}</p>
    </div>
  );
}

/** Vòng tròn theo nhịp thở hoặc theo hiệp tập. Bật giảm chuyển động thì vòng đứng yên, chỉ còn chữ và số đếm. */
function Paced({ at, total, unit, onDone }) {
  const began = useRef(performance.now());
  const ring = useRef(null);
  const [now, setNow] = useState(() => at(0));
  useEffect(() => {
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
    let raf = 0;
    let shown = '';
    const tick = (t) => {
      const next = at(Math.max(0, t - began.current) / 1000);
      if (!next) { onDone(); return; }
      if (!still) ring.current.style.setProperty('--fill', next.size ?? next.part);
      const key = `${next.label} ${next.round} ${next.left}`;
      if (key !== shown) {
        if (next.kind && !shown.startsWith(`${next.label} ${next.round} `)) sound.sfx(next.kind === 'work' ? 'resume' : 'pause');
        shown = key;
        setNow(next);
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);
  return (
    <div className="lumi-calm-paced">
      <div ref={ring} className={`lumi-calm-ring ${now.kind || 'breath'}`}><b>{now.left}</b></div>
      <h2 aria-live="polite">{now.label}</h2>
      <p>{unit} {now.round} trên {total}</p>
    </div>
  );
}

/** Màn hình yên tĩnh: đồng hồ, nhịp thở hoặc bài tập. `view` là phần `show` backend gửi kèm khi xong việc. */
export default function CalmScreen({ view, light, onClose }) {
  const box = useRef(null);
  useEffect(() => {
    const back = document.activeElement;
    box.current.focus();
    if (view.what === 'clock') box.current.requestFullscreen?.().catch(() => {});
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    const onFull = () => { if (!document.fullscreenElement) onClose(); }; // Esc lúc toàn màn hình chỉ thoát toàn màn hình, không gửi phím
    window.addEventListener('keydown', onKey);
    document.addEventListener('fullscreenchange', onFull);
    return () => {
      window.removeEventListener('keydown', onKey);
      document.removeEventListener('fullscreenchange', onFull);
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      back?.focus?.();
    };
  }, []);
  const finish = () => { sound.sfx('done'); onClose(); };
  return (
    <div ref={box} tabIndex={-1} role="dialog" aria-label={view.title} data-testid="lumi-calm"
      className={`lumi-calm no-drag ${light ? 'light' : 'dark'}`} onClick={view.what === 'clock' ? onClose : undefined}>
      {view.what === 'clock' && <Clock />}
      {view.what === 'breathe' && <Paced at={breathAt} total={BREATH_ROUNDS} unit="Vòng" onDone={finish} />}
      {view.what === 'workout' && <Paced at={(s) => workoutAt(s, view)} total={view.rounds} unit="Hiệp" onDone={finish} />}
      <button type="button" onClick={onClose} aria-label="Đóng"><X size={18} /></button>
    </div>
  );
}
