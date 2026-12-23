import React, { useEffect, useRef } from 'react';
import { drawLumi } from './drawLumi';

const IDLE_CHAIN = ['happy', 'blink_calm', 'look_left', 'zen', 'sleepy', 'smile'];
const NEAR_PX = 150;
const CLOSE_MS = 95;
const OPEN_MS = 155;
const SLEEP_AFTER_MS = 5 * 60 * 1000;

const reducedMotion = () => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);

const speedOf = (mood, near) => {
  if (mood === 'agent_timer' || mood === 'resume') return 1.45;
  if (mood === 'voice') return 2;
  if (mood === 'pause') return 0.14;
  if (mood === 'sleep') return 0.35;
  if (near || mood === 'think') return 1.02;
  const h = new Date().getHours();
  return h >= 22 || h < 5 ? 0.42 : 0.65;
};

/**
 * Lumi. Không truyền `mood` thì Lumi tự đổi nét mặt khi rảnh; `follow` cho mắt nhìn theo chuột khi chuột ở gần.
 * Mỗi lần đổi nét mặt đều chớp mắt để hai nét không nhảy cóc.
 */
export default function Lumi({ size = 126, mood = null, light = true, follow = false, symbols = true, eyes = 1, className = '', ...rest }) {
  const canvasRef = useRef(null);
  const propsRef = useRef({});
  propsRef.current = { mood, light, follow, symbols, eyes };

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    const px = Math.round(size * Math.min(2, Math.max(1.5, window.devicePixelRatio || 1)));
    canvas.width = px;
    canvas.height = px;

    const still = reducedMotion();
    const small = size < 48;
    const gaze = [0, 0];
    const target = [0, 0];
    let near = false;
    let shown = propsRef.current.mood || 'happy';
    let pending = null;
    let blinkAt = -Infinity;
    let idleIdx = 0;
    let nextIdle = performance.now() + 6500;
    let lastActive = performance.now();
    let lastFrame = 0;
    let raf = 0;

    const wanted = (now) => {
      const p = propsRef.current;
      if (p.mood) return p.mood;
      if (near) return 'curious';
      if (now - lastActive > SLEEP_AFTER_MS) return 'sleep';
      return IDLE_CHAIN[idleIdx];
    };

    const paint = (now, blink) => {
      const p = propsRef.current;
      drawLumi(ctx, still ? 0 : now / 1000, {
        mood: shown,
        light: p.light,
        speed: speedOf(shown, near),
        glow: shown === 'agent_timer' ? 1.15 : 1,
        gaze: p.follow ? gaze : [0, 0],
        blink,
        symbols: p.symbols && !small,
        eyes: p.eyes,
      });
    };

    function frame(now) {
      raf = requestAnimationFrame(frame);
      // Lumi nhỏ trên đầu trang và trong ô nhập chỉ cần 30 hình mỗi giây.
      if (now - lastFrame < (small ? 32 : 15)) return;
      lastFrame = now;
      if (now >= nextIdle && !near) {
        idleIdx = (idleIdx + 1) % IDLE_CHAIN.length;
        nextIdle = now + 6500 + Math.random() * 3500;
      }
      const next = wanted(now);
      if (next !== shown && pending === null) {
        pending = next;
        blinkAt = now;
      }
      let blink = 0;
      const dt = now - blinkAt;
      if (dt < CLOSE_MS) blink = dt / CLOSE_MS;
      else {
        if (pending !== null) {
          shown = pending;
          pending = null;
        }
        if (dt < CLOSE_MS + OPEN_MS) blink = 1 - (dt - CLOSE_MS) / OPEN_MS;
      }
      gaze[0] += (target[0] - gaze[0]) * 0.14;
      gaze[1] += (target[1] - gaze[1]) * 0.14;
      paint(now, blink);
    }

    function onMove(e) {
      lastActive = performance.now();
      if (!propsRef.current.follow) return;
      const r = canvas.getBoundingClientRect();
      const dx = e.clientX - (r.left + r.width / 2);
      const dy = e.clientY - (r.top + r.height / 2);
      near = Math.hypot(dx, dy) <= NEAR_PX;
      target[0] = near ? Math.max(-1, Math.min(1, dx / 90)) : 0;
      target[1] = near ? Math.max(-1, Math.min(1, dy / 90)) : 0;
    }
    const onKey = () => { lastActive = performance.now(); };
    const onLeave = () => { near = false; target[0] = 0; target[1] = 0; };
    const onVisible = () => {
      cancelAnimationFrame(raf);
      if (!document.hidden) raf = requestAnimationFrame(frame);
    };

    if (still) {
      // Người dùng bật giảm chuyển động: vẽ một hình tĩnh, chỉ vẽ lại khi nét mặt hoặc màu đổi.
      canvas.lumiRepaint = () => { shown = propsRef.current.mood || 'happy'; paint(0, 0); };
      canvas.lumiRepaint();
      return undefined;
    }
    window.addEventListener('pointermove', onMove);
    window.addEventListener('keydown', onKey);
    document.documentElement.addEventListener('pointerleave', onLeave);
    document.addEventListener('visibilitychange', onVisible);
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('keydown', onKey);
      document.documentElement.removeEventListener('pointerleave', onLeave);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [size]);

  useEffect(() => { canvasRef.current?.lumiRepaint?.(); }, [mood, light, eyes]);

  return <canvas ref={canvasRef} className={`lumi-canvas ${className}`} style={{ width: size, height: size }} aria-hidden="true" {...rest} />;
}
