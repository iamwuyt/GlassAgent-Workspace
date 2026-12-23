import React, { useEffect, useRef, useState } from 'react';
import intros from './intros.json';
import { drawLumi } from './drawLumi';
import { beatAt, introPose, pickIntro } from './introPose.mjs';
import { sound } from './sound';

const LAST_KEY = 'lumi-last-intro';
const SHOWN_KEY = 'lumi-intro-shown';
/** Xem hết đoạn mở đầu thì tự vào app sau chừng này, không bắt bấm nút. */
const LINGER_MS = 1600;
const SIZE = 200;

const STINGS = { minimal: 'intro_zen', dynamic: 'intro_pulse', cute: 'intro_cute', cinematic: 'intro_cine', interactive: 'intro_zen' };

/** Đoạn mở đầu cho lần mở app này; null khi đã xem, khi tắt trong Cài đặt hoặc khi máy bật giảm chuyển động. */
export function nextIntro(enabled) {
  try {
    if (!enabled || sessionStorage.getItem(SHOWN_KEY) || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return null;
    const intro = pickIntro(intros, localStorage.getItem(LAST_KEY));
    sessionStorage.setItem(SHOWN_KEY, '1');
    localStorage.setItem(LAST_KEY, intro.id);
    return intro;
  } catch (_) {
    return null;
  }
}

/** Một đoạn mở đầu khác đoạn vừa xem, khi người dùng nhờ chiếu lại. */
export function anotherIntro() {
  const intro = pickIntro(intros, localStorage.getItem(LAST_KEY));
  localStorage.setItem(LAST_KEY, intro.id);
  return intro;
}

/** Màn hình mở đầu cùng Lumi. Luôn nền trắng, bỏ qua được bất cứ lúc nào bằng nút, phím Esc hoặc Enter. */
export default function Intro({ intro, onDone }) {
  const canvasRef = useRef(null);
  const barRef = useRef(null);
  const [beat, setBeat] = useState(0);
  const [ended, setEnded] = useState(false);
  const [awake, setAwake] = useState(false);
  const live = useRef({});
  live.current = { beat, awake, onDone };

  const leave = useRef(() => {
    sound.stopMusic();
    live.current.onDone();
  }).current;

  useEffect(() => {
    sound.track(intro.track);
    if (sound.musicOff()) sound.sfx(STINGS[intro.id]); // tắt nhạc nền thì vẫn có một tiếng chào ngắn
    const ctx = canvasRef.current.getContext('2d');
    const px = Math.round(SIZE * Math.min(2, Math.max(1.5, window.devicePixelRatio || 1)));
    canvasRef.current.width = px;
    canvasRef.current.height = px;
    const eyes = { x: 0, y: 0, tx: 0, ty: 0 };
    const began = performance.now();
    let raf = 0;
    let shown = -1;

    function frame(now) {
      raf = requestAnimationFrame(frame);
      const e = Math.min(intro.sec, (now - began) / 1000);
      const i = beatAt(intro.beats, e);
      if (i !== shown) {
        shown = i;
        setBeat(i);
        sound.sfx(intro.beats[i].sfx);
      }
      if (e >= intro.sec) setEnded(true);
      const p = introPose(intro.id, e);
      eyes.x += (eyes.tx - eyes.x) * 0.14;
      eyes.y += (eyes.ty - eyes.y) * 0.14;
      canvasRef.current.style.transform = `translateY(${(p.y * SIZE) / 260}px) scale(${p.scaleX}, ${p.scaleY}) rotate(${p.tilt}rad)`;
      drawLumi(ctx, now / 1000, {
        ...p, light: true, mood: live.current.awake ? 'smile' : intro.beats[i].mood,
        gaze: p.follow ? [eyes.x, eyes.y] : [p.gaze, 0], sparkles: p.sparkles || live.current.awake,
      });
      barRef.current.style.transform = `scaleX(${e / intro.sec})`;
    }
    function onMove(ev) {
      const r = canvasRef.current.getBoundingClientRect();
      eyes.tx = Math.max(-1, Math.min(1, (ev.clientX - r.left - r.width / 2) / 220));
      eyes.ty = Math.max(-1, Math.min(1, (ev.clientY - r.top - r.height / 2) / 220));
    }
    function onKey(ev) {
      if (ev.key !== 'Escape' && ev.key !== 'Enter') return;
      ev.preventDefault();
      leave();
    }
    raf = requestAnimationFrame(frame);
    window.addEventListener('pointermove', onMove);
    window.addEventListener('keydown', onKey);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('keydown', onKey);
    };
  }, [intro, leave]);

  useEffect(() => {
    if (!ended && !awake) return undefined;
    const t = setTimeout(leave, LINGER_MS);
    return () => clearTimeout(t);
  }, [ended, awake, leave]);

  function tapLumi() {
    if (intro.id === 'interactive' && !awake) {
      setAwake(true);
      sound.sfx('wake_tap');
    } else sound.sfx('blink');
  }

  const { title, sub } = awake ? { title: 'Lumi đã sẵn sàng!', sub: 'Chào mừng bạn đến với không gian làm việc GlassAgent.' } : intro.beats[beat];
  const ready = ended || awake;
  return (
    <div className="lumi-intro" role="dialog" aria-label="Màn hình mở đầu" data-testid="lumi-intro" data-intro={intro.id}>
      {intro.sheen && <div className="lumi-intro-sheen" />}
      <div className="lumi-intro-top drag-region">
        <span>GlassAgent</span>
        <button type="button" className="no-drag" onClick={leave}>Bỏ qua</button>
      </div>
      <div className="lumi-intro-stage">
        <button type="button" className="lumi-intro-lumi" onClick={tapLumi} aria-label="Chạm vào Lumi">
          <canvas ref={canvasRef} style={{ width: SIZE, height: SIZE }} />
        </button>
        <div className="lumi-intro-text" key={awake ? 'awake' : beat} aria-live="polite">
          <h1>{title}</h1>
          <p>{sub}</p>
        </div>
      </div>
      <div className="lumi-intro-foot">
        <div className="lumi-intro-bar" hidden={ready}><i ref={barRef} /></div>
        {ready && <button type="button" className="lumi-intro-go" onClick={leave}>{intro.button}</button>}
      </div>
    </div>
  );
}
