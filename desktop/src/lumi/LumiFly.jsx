import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import Lumi from './Lumi';

const FLY_MS = 560;
let home = null; // khung của Lumi giữa màn hình ngay trước khi màn hình chính nhường chỗ cho cuộc trò chuyện

/** Gắn `ref` trả về vào Lumi giữa màn hình để vòng quanh nút gửi biết Lumi phải bay từ đâu tới. */
export function useLumiHome() {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const el = ref.current;
    return () => {
      const box = el.getBoundingClientRect();
      home = { box, at: performance.now() };
    };
  }, []);
  return ref;
}

const middle = (r) => [r.left + r.width / 2, r.top + r.height / 2];

/** Vòng Lumi quanh nút gửi. `chatting` vừa bật thì Lumi lớn giữa màn hình bay xuống và thu nhỏ dần vào đúng chỗ này. */
export function LumiRing({ size, light, mood, chatting }) {
  const slot = useRef(null);
  const ghost = useRef(null);
  const [from, setFrom] = useState(null);

  useLayoutEffect(() => {
    if (!chatting) return;
    const start = home;
    home = null;
    if (!start || performance.now() - start.at > 200 || window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) return;
    setFrom(start.box);
  }, [chatting]);

  useEffect(() => {
    if (!from) return undefined;
    const [x0, y0] = middle(from);
    let raf = 0;
    let began = 0;
    const move = (now) => {
      began ||= now;
      const p = Math.min(1, (now - began) / FLY_MS);
      const k = p < 0.5 ? 4 * p ** 3 : 1 - (2 - 2 * p) ** 3 / 2;
      // Ô nhập cũng đang trượt xuống đáy nên phải đo lại đích ở từng khung hình.
      const [x1, y1] = middle(slot.current.getBoundingClientRect());
      const scale = 1 + (size / from.width - 1) * k;
      ghost.current.style.transform = `translate(${(x1 - x0) * k}px, ${(y1 - y0) * k}px) scale(${scale})`;
      if (p < 1) raf = requestAnimationFrame(move);
      else setFrom(null);
    };
    raf = requestAnimationFrame(move);
    return () => cancelAnimationFrame(raf);
  }, [from, size]);

  return (
    <span ref={slot} className="lumi-ring">
      <Lumi size={size} light={light} mood={mood} eyes={0} style={{ width: size, height: size, visibility: from ? 'hidden' : 'visible' }} />
      {from && createPortal(
        <div ref={ghost} className="lumi-fly" data-testid="lumi-fly" style={{ left: from.left, top: from.top }} aria-hidden="true">
          <Lumi size={from.width} light={light} mood={mood} symbols={false} />
        </div>,
        document.body,
      )}
    </span>
  );
}
