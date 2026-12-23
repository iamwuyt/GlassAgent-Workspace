import React, { useEffect, useRef } from 'react';
import { drawLumi } from './drawLumi';
import { LumiMotion } from './faces.mjs';

const NEAR_PX = 150;

const reducedMotion = () => Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);

let eyeColor = 'auto';
/** Màu mắt dùng chung cho mọi Lumi trong app: auto theo nền, white hoặc black. */
export const setLumiEyes = (value) => { eyeColor = value; };

let saver = false;
/** Chế độ tiết kiệm pin: mọi Lumi vẽ 24 hình mỗi giây. */
export const setLumiSaver = (on) => { saver = on; };

let gazing = true;
/** Mắt Lumi có nhìn theo con trỏ chuột không, dùng chung cho mọi Lumi trong app. */
export const setLumiGaze = (on) => { gazing = on; };

/**
 * Lumi. Không truyền `mood` thì Lumi tự đi theo các chuỗi 30 nét mặt; `follow` cho mắt nhìn theo chuột khi chuột ở gần.
 * Mỗi lần đổi nét đều chớp mắt và nảy nhẹ để hai nét không nhảy cóc.
 */
export default function Lumi({ size = 126, mood = null, light = true, follow = false, symbols = true, eyes = 1, onSleep, className = '', ...rest }) {
  const canvasRef = useRef(null);
  const propsRef = useRef({});
  propsRef.current = { mood, light, follow, symbols, eyes, onSleep };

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
    const motion = new LumiMotion(performance.now());
    let lastFrame = 0;
    let raf = 0;

    const paint = (now, extra) => {
      const p = propsRef.current;
      drawLumi(ctx, still ? 0 : now / 1000, {
        light: p.light,
        gaze: p.follow ? gaze : [0, 0],
        symbols: p.symbols && !small,
        eyes: p.eyes,
        eyeColor,
        ...extra,
      });
    };

    function frame(now) {
      raf = requestAnimationFrame(frame);
      // Lumi nhỏ trên đầu trang và trong ô nhập chỉ cần 30 hình mỗi giây.
      if (now - lastFrame < (saver ? 41 : small ? 32 : 15)) return;
      lastFrame = now;
      const m = motion;
      const awake = m.mood !== 'sleep';
      m.step(now, propsRef.current.mood, near, new Date().getHours());
      if (awake && m.mood === 'sleep') propsRef.current.onSleep?.();
      gaze[0] += (target[0] - gaze[0]) * 0.14;
      gaze[1] += (target[1] - gaze[1]) * 0.14;
      paint(now, {
        mood: m.mood,
        face: m.face,
        flow: m.flow,
        glow: m.mood === 'agent_timer' ? 1.15 : 1,
        lid: [m.lidX, m.lidY],
        squash: m.squash,
        look: [m.lookX, m.lookY, m.tilt],
        symbol: m.symbol,
        age: m.age,
      });
    }

    function onMove(e) {
      motion.wake(performance.now());
      if (!propsRef.current.follow) return;
      if (!gazing) { onLeave(); return; }
      const r = canvas.getBoundingClientRect();
      const dx = e.clientX - (r.left + r.width / 2);
      const dy = e.clientY - (r.top + r.height / 2);
      near = Math.hypot(dx, dy) <= NEAR_PX;
      target[0] = near ? Math.max(-1, Math.min(1, dx / 90)) : 0;
      target[1] = near ? Math.max(-1, Math.min(1, dy / 90)) : 0;
    }
    const onKey = () => motion.wake(performance.now());
    const onTap = () => motion.kick();
    const onJump = (e) => motion.jump(performance.now(), e.detail === 'rest');
    const onLeave = () => { near = false; target[0] = 0; target[1] = 0; };
    const onVisible = () => {
      cancelAnimationFrame(raf);
      if (!document.hidden) raf = requestAnimationFrame(frame);
    };

    if (still) {
      // Người dùng bật giảm chuyển động: vẽ một hình tĩnh, chỉ vẽ lại khi nét mặt hoặc màu đổi.
      canvas.lumiRepaint = () => paint(0, { mood: propsRef.current.mood || 'happy' });
      canvas.lumiRepaint();
      return undefined;
    }
    window.addEventListener('pointermove', onMove);
    window.addEventListener('keydown', onKey);
    window.addEventListener('lumi-face', onJump);
    const tapArea = canvas.closest('button');
    tapArea?.addEventListener('pointerdown', onTap);
    document.documentElement.addEventListener('pointerleave', onLeave);
    document.addEventListener('visibilitychange', onVisible);
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('lumi-face', onJump);
      tapArea?.removeEventListener('pointerdown', onTap);
      document.documentElement.removeEventListener('pointerleave', onLeave);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [size]);

  useEffect(() => { canvasRef.current?.lumiRepaint?.(); }, [mood, light, eyes]);

  return <canvas ref={canvasRef} className={`lumi-canvas ${className}`} style={{ width: size, height: size }} aria-hidden="true" {...rest} />;
}
