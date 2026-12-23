import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import steps from './tour.json';
import Lumi from './Lumi';
import { sound } from './sound';

const GAP = 14;
const EDGE = 12;

/** Vị trí của nút đang được giới thiệu; null khi nút đó không có trên màn hình. */
function rectOf(selector, frame) {
  const el = selector && document.querySelector(selector);
  const r = el?.getBoundingClientRect();
  if (!r?.width || !r.height) return null;
  const f = frame.getBoundingClientRect();
  return { left: r.left - f.left - 6, top: r.top - f.top - 6, width: r.width + 12, height: r.height + 12 };
}

/** Hướng dẫn 8 bước: Lumi chỉ vào từng nút thật trên màn hình. `onDone(true)` khi xem hết, `onDone(false)` khi bỏ qua. */
export default function Tour({ light, onDone }) {
  const frameRef = useRef(null);
  const cardRef = useRef(null);
  const nextRef = useRef(null);
  const [at, setAt] = useState(0);
  const [spot, setSpot] = useState(null);
  const [place, setPlace] = useState(null);
  const step = steps[at];
  const last = at === steps.length - 1;

  useEffect(() => { sound.track('guide'); }, []);
  useEffect(() => {
    sound.sfx(step.sfx);
    nextRef.current?.focus({ preventScroll: true });
  }, [step]);

  useLayoutEffect(() => {
    function layout() {
      const frame = frameRef.current;
      const card = cardRef.current;
      const s = rectOf(step.target, frame);
      const w = frame.clientWidth;
      const h = frame.clientHeight;
      setSpot(s);
      if (!s) {
        setPlace({ left: (w - card.offsetWidth) / 2, top: (h - card.offsetHeight) / 2 });
        return;
      }
      const below = s.top + s.height / 2 < h / 2;
      const top = below ? s.top + s.height + GAP : s.top - card.offsetHeight - GAP;
      setPlace({
        left: Math.max(EDGE, Math.min(w - card.offsetWidth - EDGE, s.left + s.width / 2 - card.offsetWidth / 2)),
        top: Math.max(EDGE, Math.min(h - card.offsetHeight - EDGE, top)),
      });
    }
    layout();
    window.addEventListener('resize', layout);
    return () => window.removeEventListener('resize', layout);
  }, [step]);

  function finish(completed) {
    sound.stopMusic();
    if (completed) sound.track('sunset');
    else sound.sfx('reject_cancel');
    onDone(completed);
  }
  const back = () => setAt((i) => Math.max(0, i - 1));
  const next = () => (last ? finish(true) : setAt(at + 1));

  // Nghe ở cửa sổ vì ô chat phía sau có thể đang giữ con trỏ khi hướng dẫn mở ra.
  const onKey = useRef(null);
  onKey.current = (e) => {
    if (e.key === 'Escape') finish(false);
    else if (e.key === 'ArrowRight') next();
    else if (e.key === 'ArrowLeft') back();
    else if (e.key === 'Tab') {
      // Giữ con trỏ bàn phím trong thẻ hướng dẫn.
      const all = [...cardRef.current.querySelectorAll('button:not(:disabled)')];
      const i = all.indexOf(document.activeElement) + (e.shiftKey ? -1 : 1);
      all[(i + all.length) % all.length].focus();
      e.preventDefault();
    } else if (cardRef.current.contains(e.target)) return;
    else e.preventDefault();
    e.stopPropagation();
  };
  useEffect(() => {
    const listen = (e) => onKey.current(e);
    window.addEventListener('keydown', listen, true);
    return () => window.removeEventListener('keydown', listen, true);
  }, []);

  return (
    <div className={`lumi-tour ${spot ? '' : 'plain'}`} ref={frameRef} role="dialog" aria-modal="true" aria-label="Hướng dẫn sử dụng" data-testid="lumi-tour">
      {spot && <div className="lumi-tour-spot" style={spot} />}
      <div className="lumi-tour-card" ref={cardRef} style={place || { visibility: 'hidden' }}>
        <Lumi size={78} light={light} mood={step.mood} />
        <div className="lumi-tour-body" aria-live="polite">
          <div className="lumi-tour-head"><h2>{at + 1}. {step.title}</h2><span>{at + 1}/{steps.length}</span></div>
          <p>{step.body}</p>
          <small>Mẹo: {step.tip}</small>
          <div className="lumi-tour-bar"><i style={{ transform: `scaleX(${(at + 1) / steps.length})` }} /></div>
          <div className="lumi-tour-foot">
            <button type="button" onClick={() => finish(false)}>Bỏ qua</button>
            <span />
            <button type="button" onClick={back} disabled={at === 0}>Quay lại</button>
            <button type="button" className="go" ref={nextRef} onClick={next}>{last ? 'Hoàn tất' : 'Tiếp theo'}</button>
          </div>
        </div>
      </div>
    </div>
  );
}
