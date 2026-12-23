import React, { useEffect, useRef } from 'react';
import { drawLumi } from './drawLumi';
import { LAN_H, LAN_W, lanScene } from './lanScene.mjs';

const TAU = Math.PI * 2;
/** Cắt bớt phần trống quanh khung maket để chữ trong thẻ nhỏ vẫn đọc được. */
const LEFT = 85;
const WIDTH = LAN_W - LEFT * 2;
/** Vòng tròn ba máy trở lên cao hơn cảnh hai máy: [mép trên, chiều cao]. */
const frameOf = (count) => (count > 2 ? [50, 475] : [80, 370]);

function label(ctx, x, y, text, light, strong, size = strong ? 25 : 22) {
  ctx.font = `600 ${size}px 'Segoe UI Variable Text', 'Segoe UI', system-ui, sans-serif`;
  let shown = text;
  while (shown.length > 4 && ctx.measureText(shown).width > (strong ? 270 : 230)) shown = `${shown.slice(0, -2).trimEnd()}…`;
  const w = ctx.measureText(shown).width + 30;
  const h = strong ? 42 : 36;
  ctx.beginPath();
  ctx.roundRect(x - w / 2, y - h / 2, w, h, h / 2);
  ctx.fillStyle = light ? 'rgba(255,255,255,0.94)' : 'rgba(22,27,40,0.92)';
  ctx.fill();
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = strong ? 'rgba(249,115,22,0.55)' : light ? 'rgba(15,23,42,0.14)' : 'rgba(255,255,255,0.2)';
  ctx.stroke();
  ctx.fillStyle = light ? '#0f172a' : '#f8fafc';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(shown, x, y + 1);
}

/** Tia nối giữa hai Lumi: dải sáng, hai sóng dữ liệu và các hạt chạy qua lại. */
function beam(ctx, t, x1, x2, y, alpha) {
  const mid = (x1 + x2) / 2;
  const half = (Math.max(0, x2 - x1 - 172) * alpha) / 2;
  const [a, b] = [mid - half, mid + half];
  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.lineCap = 'round';
  const band = ctx.createLinearGradient(a, y, b, y);
  band.addColorStop(0, 'rgba(249,115,22,0.15)');
  band.addColorStop(0.5, 'rgba(56,189,248,0.85)');
  band.addColorStop(1, 'rgba(249,115,22,0.15)');
  ctx.strokeStyle = band;
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.moveTo(a, y);
  ctx.lineTo(b, y);
  ctx.stroke();
  [['rgba(249,115,22,0.85)', 0], ['rgba(56,189,248,0.85)', Math.PI]].forEach(([color, shift]) => {
    ctx.beginPath();
    for (let i = 0; i <= 40; i += 1) {
      const f = i / 40;
      ctx.lineTo(a + (b - a) * f, y + Math.sin(f * Math.PI * 3 - t * 6.5 + shift) * 14 * Math.sin(Math.PI * f));
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.2;
    ctx.stroke();
  });
  const r = (16 + Math.sin(t * 5.2) * 4) * 2.2;
  const node = ctx.createRadialGradient(mid, y, 2, mid, y, r);
  node.addColorStop(0, 'rgba(255,255,255,0.95)');
  node.addColorStop(0.4, 'rgba(249,115,22,0.72)');
  node.addColorStop(1, 'rgba(56,189,248,0)');
  ctx.fillStyle = node;
  ctx.beginPath();
  ctx.arc(mid, y, r, 0, TAU);
  ctx.fill();
  for (let k = 0; k < 4; k += 1) {
    const p = (t * 0.85 + k * 0.25) % 1;
    ctx.fillStyle = k % 2 ? '#38bdf8' : '#f97316';
    ctx.beginPath();
    ctx.arc(k % 2 ? b - (b - a) * p : a + (b - a) * p, y + Math.sin(p * TAU + k) * 9, 3.2, 0, TAU);
    ctx.fill();
  }
  ctx.restore();
}

/** Cảnh ghép máy. `names` gồm máy này và các máy đang nối; `latency` là độ trễ đo được, chưa có thì chỉ ghi LAN. */
export default function LanCanvas({ names, latency = null, light = true, width = 300 }) {
  const ref = useRef(null);
  const [top, height] = frameOf(names.length);
  const live = useRef({});
  live.current = { names, latency, light };

  useEffect(() => {
    const cv = ref.current;
    const ctx = cv.getContext('2d');
    const k = (width * Math.min(2, Math.max(1.5, window.devicePixelRatio || 1))) / WIDTH;
    cv.width = Math.round(WIDTH * k);
    cv.height = Math.round(height * k);
    const stamp = document.createElement('canvas');
    stamp.width = Math.round(190 * k);
    stamp.height = stamp.width;
    const pen = stamp.getContext('2d');
    const began = performance.now();
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
    let raf = 0;

    const draw = (now) => {
      const t = still ? 4 : (now - began) / 1000;
      const { names: who, latency: ms, light: day } = live.current;
      const scene = lanScene(who.length, t);
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, cv.width, cv.height);
      ctx.setTransform(k, 0, 0, k, -LEFT * k, -top * k);
      const lan = ms ? `LAN · ${ms} ms` : 'LAN đã nối';
      if (scene.beam > 0.01) {
        const [a, b] = scene.lumis;
        beam(ctx, t, a.x, b.x, scene.beamY, scene.beam);
        label(ctx, LAN_W / 2, scene.beamY - 72, scene.linked ? lan : 'Đang nối LAN', day, true);
      } else if (who.length > 2) {
        label(ctx, LAN_W / 2, LAN_H / 2, `${who.length} Thiết bị · LAN Đồng bộ`, day, true, 20);
      }
      // Lumi ở phía sau vẽ trước để Lumi phía trước che lên.
      scene.lumis.map((l, i) => ({ ...l, i })).sort((a, b) => a.y - b.y).forEach((l) => {
        drawLumi(pen, t + l.i * 0.7, { mood: 'idle', face: l.face, light: day, symbols: false, flow: t + l.i * 0.7 });
        ctx.save();
        ctx.translate(l.x, l.y);
        ctx.rotate(l.rot);
        ctx.scale(l.sx, l.sy);
        ctx.drawImage(stamp, -l.size / 2, -l.size / 2, l.size, l.size);
        ctx.restore();
        label(ctx, l.x, l.labelY, who[l.i], day);
      });
      if (!still) raf = requestAnimationFrame(draw);
    };
    draw(began);
    return () => cancelAnimationFrame(raf);
  }, [width, names.length, light]);

  return <canvas ref={ref} style={{ width, height: (width * height) / WIDTH, display: 'block' }} role="img" aria-label={`Đã kết nối: ${names.join(', ')}`} />;
}
