import { faceItems, faceSway } from './faces.mjs';

// Vẽ Lumi bằng Canvas 2D: vòng kính 5 lớp và đôi mắt. Mọi số đo theo khung thiết kế 260 đơn vị.
// Bản Android (LumiRenderer.kt) và iPhone (ios/Shared/LumiDrawing.swift) dùng cùng công thức; sửa một nơi thì sửa cả ba.
const TAU = Math.PI * 2;
const SEGMENTS = 104;
/** Sóng cam lan ba lượt rồi thôi, để thẻ xong việc không nhấp nháy mãi. */
const DONE_WAVES_MS = 6000;

const HALO = {
  light: ['56,189,248', 0.22],
  dark: ['139,92,246', 0.28],
  amber: ['249,115,22', 0.4],
  crimson: ['244,63,94', 0.44],
  frozen: ['125,211,252', 0.3],
};

// [lệch pha, lệch bán kính, bề rộng, màu đầu, màu cuối]
const RIBBONS = {
  prism: [
    [0, -4.5, 9.5, 'rgba(56,189,248,0.86)', 'rgba(244,114,182,0.78)'],
    [1.5, 3.5, 8.5, 'rgba(167,139,250,0.80)', 'rgba(251,146,60,0.76)'],
    [3, 0, 6.5, 'rgba(255,255,255,0.94)', 'rgba(253,224,71,0.60)'],
  ],
  amber: [
    [0, -4, 9, 'rgba(249,115,22,0.92)', 'rgba(251,191,36,0.84)'],
    [1.5, 4, 8, 'rgba(255,255,255,0.90)', 'rgba(251,146,60,0.82)'],
  ],
  crimson: [
    [0, -4, 9.5, 'rgba(244,63,94,0.94)', 'rgba(251,113,133,0.85)'],
    [1.5, 4, 8, 'rgba(255,228,230,0.90)', 'rgba(225,29,72,0.86)'],
  ],
  frozen: [[0, -4, 8, 'rgba(224,242,254,0.88)', 'rgba(125,211,252,0.75)']],
};

export function toneOf(mood) {
  if (mood === 'red_lock') return 'crimson';
  if (mood === 'freeze') return 'frozen';
  if (mood === 'ask' || mood === 'voice' || mood === 'done') return 'amber';
  return 'prism';
}

function drawRing(ctx, size, t, { baseR, tone, light, flow, glow, wobble, arc, pulse, sparkles }) {
  const c = size / 2;
  const sc = size / 260;
  const R = baseR * sc;
  const frozen = tone === 'frozen';
  const f = frozen ? 0 : flow;
  const wob = (frozen ? 1.2 : wobble) * sc;
  const thick = 1.04 * sc;

  // Quầng sáng loang ra ngoài vòng, mềm và không có viền cứng.
  if (pulse > 0.001 && pulse < 0.999) {
    const fade = Math.sin(pulse * Math.PI) * (1 - pulse * 0.45);
    const wave = R * (0.94 + pulse * 0.48);
    const band = 18 * sc;
    const g = ctx.createRadialGradient(c, c, Math.max(1, wave - band), c, c, wave + band);
    g.addColorStop(0, 'rgba(249,115,22,0)');
    g.addColorStop(0.5, `rgba(249,115,22,${0.16 * fade})`);
    g.addColorStop(0.75, `rgba(56,189,248,${0.1 * fade})`);
    g.addColorStop(1, 'rgba(56,189,248,0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(c, c, wave + band, 0, TAU);
    ctx.fill();
  }

  const [rgb, alpha] = HALO[tone === 'prism' ? (light ? 'light' : 'dark') : tone];
  const halo = ctx.createRadialGradient(c, c, R - 14 * sc, c, c, R + 28 * sc);
  halo.addColorStop(0, `rgba(${rgb},0)`);
  halo.addColorStop(0.55, `rgba(${rgb},${Math.min(1, alpha * glow)})`);
  halo.addColorStop(1, `rgba(${rgb},0)`);
  ctx.fillStyle = halo;
  ctx.beginPath();
  ctx.arc(c, c, R + 28 * sc, 0, TAU);
  ctx.fill();

  const path = (po, ro, k) => {
    ctx.beginPath();
    const last = arc >= 0.999 ? SEGMENTS - 1 : Math.max(3, Math.round(SEGMENTS * arc));
    for (let i = 0; i <= last; i += 1) {
      const a = -Math.PI / 2 + (i / SEGMENTS) * TAU;
      const r = R + ro * sc
        + Math.sin(a * 3 + f * 1.45 + po) * wob * k
        + Math.cos(a * 5 - f * 1.1 + po * 1.7) * wob * 0.55 * k
        + Math.sin(a * 7 + f * 0.8) * wob * 0.24 * k;
      ctx.lineTo(c + Math.cos(a) * r, c + Math.sin(a) * r);
    }
    if (arc >= 0.999) ctx.closePath();
  };
  ctx.lineCap = 'round';

  path(0, 0, 1);
  ctx.lineWidth = 22 * thick;
  ctx.strokeStyle = light ? 'rgba(203,213,225,0.72)' : frozen ? 'rgba(186,230,253,0.32)' : 'rgba(220,232,255,0.18)';
  ctx.stroke();

  ctx.save();
  ctx.globalCompositeOperation = light ? 'source-over' : 'screen';
  RIBBONS[tone].forEach(([po, ro, w, c1, c2], i) => {
    path(po, ro, 1.04);
    const g = f * 0.45 + i * 1.1;
    const gx = Math.cos(g) * R;
    const gy = Math.sin(g) * R;
    const grad = ctx.createLinearGradient(c + gx, c + gy, c - gx, c - gy);
    grad.addColorStop(0, c1);
    grad.addColorStop(1, c2);
    ctx.lineWidth = w * thick;
    ctx.strokeStyle = grad;
    ctx.stroke();
  });
  ctx.restore();

  path(-0.4, 8, 1);
  ctx.lineWidth = 3 * thick;
  ctx.strokeStyle = 'rgba(255,255,255,0.82)';
  ctx.stroke();

  if (sparkles) {
    for (let k = 0; k < 5; k += 1) {
      const a = t * 1.4 + (k * TAU) / 5;
      const r = R + (20 + Math.sin(t * 3 + k) * 7) * sc;
      ctx.fillStyle = k % 2 ? 'rgba(125,211,252,0.85)' : 'rgba(251,146,60,0.85)';
      ctx.beginPath();
      ctx.arc(c + Math.cos(a) * r, c + Math.sin(a) * r, (2.6 + Math.sin(t * 5 + k) * 1.1) * sc, 0, TAU);
      ctx.fill();
    }
  }
}

/** Sóng cam khi xong việc: ba vòng lan từ trong vòng ra ngoài rồi tắt hẳn. */
function drawDoneWaves(ctx, size, age) {
  const s = size / 260;
  if (age >= DONE_WAVES_MS) return;
  const calm = Math.min(1, (DONE_WAVES_MS - age) / 1200);
  for (let i = 0; i < 3; i += 1) {
    const at = age / 2000 - i * 0.33;
    if (at < 0) continue;
    const k = at % 1;
    ctx.strokeStyle = `rgba(251,146,60,${(1 - k) * 0.78 * calm})`;
    ctx.lineWidth = (3.4 * (1 - k) + 1.1) * s;
    ctx.beginPath();
    ctx.arc(size / 2, size / 2, (52 + k * 76) * s, 0, TAU);
    ctx.stroke();
  }
}

/** Vẽ các hình của một trong 30 nét mặt. */
function drawItems(ctx, items, ink) {
  const inks = { ink, orange: '#fb923c', sky: '#38bdf8' };
  const base = ctx.globalAlpha;
  items.forEach(({ k, n, c, a, s }) => {
    if (a <= 0.01) return;
    ctx.globalAlpha = base * a;
    ctx.fillStyle = inks[c];
    ctx.strokeStyle = inks[c];
    if (k === 'pill') return pill(ctx, ...n);
    if (k === 'text') {
      ctx.font = `700 ${n[2]}px Inter, sans-serif`;
      return ctx.fillText(s, n[0], n[1]);
    }
    ctx.beginPath();
    if (k === 'dot') ctx.arc(n[0], n[1], n[2], 0, TAU);
    else if (k === 'arc') {
      ctx.lineWidth = n[5];
      ctx.arc(n[0], n[1], n[2], n[3], n[4]);
    } else if (k === 'line') {
      ctx.lineWidth = n[0];
      for (let i = 1; i < n.length; i += 2) ctx.lineTo(n[i], n[i + 1]);
    } else for (let i = 0; i < n.length; i += 2) ctx.lineTo(n[i], n[i + 1]);
    if (k === 'arc' || k === 'line') ctx.stroke();
    else ctx.fill();
  });
  ctx.globalAlpha = base;
}

function pill(ctx, x, y, w, h) {
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, Math.min(w, h) / 2);
  ctx.fill();
}

function arcs(ctx, y, r, up) {
  const [from, to] = up ? [1.15 * Math.PI, 1.85 * Math.PI] : [0.15 * Math.PI, 0.85 * Math.PI];
  [-17, 17].forEach((x) => {
    ctx.beginPath();
    ctx.arc(x, y, r, from, to);
    ctx.stroke();
  });
}

function drawInfinity(ctx, t, light) {
  const point = (u) => {
    const d = 1 + Math.sin(u) ** 2;
    return [(44 * Math.cos(u)) / d, (22 * Math.sin(u) * Math.cos(u)) / d];
  };
  const g = ctx.createLinearGradient(-44, -22, 44, 22);
  g.addColorStop(0, light ? '#0284c7' : '#38bdf8');
  g.addColorStop(0.5, light ? '#ea580c' : '#fb923c');
  g.addColorStop(1, light ? '#7c3aed' : '#e879f9');
  ctx.beginPath();
  for (let i = 0; i < 96; i += 1) ctx.lineTo(...point((i / 96) * TAU));
  ctx.closePath();
  ctx.strokeStyle = g;
  ctx.lineWidth = 7.5;
  ctx.stroke();
  ctx.fillStyle = '#ffffff';
  ctx.beginPath();
  ctx.arc(...point((t * 2.1) % TAU), 4.4, 0, TAU);
  ctx.fill();
}

function drawOuterSymbol(ctx, t, mood, light, symbol) {
  const lift = (1 - symbol) * 8;
  ctx.save();
  ctx.globalAlpha *= symbol;
  if (mood === 'sleep') {
    const z = Math.sin(t * 2.2) * 3 + lift;
    ctx.fillStyle = light ? '#0284c7' : '#38bdf8';
    ctx.font = '700 18px Inter, sans-serif';
    ctx.fillText('z', 64, -66 + z);
    ctx.font = '700 13px Inter, sans-serif';
    ctx.fillText('Z', 78, -80 - z + lift * 2);
  } else if (mood === 'ask') {
    const y = -84 + Math.sin(t * 3.4) * 3.5 + lift;
    ctx.fillStyle = light ? '#fff7ed' : '#1c1917';
    ctx.strokeStyle = '#f97316';
    ctx.lineWidth = 3.2;
    ctx.beginPath();
    ctx.arc(84, y, 20, 0, TAU);
    ctx.fill();
    ctx.stroke();
    ctx.shadowBlur = 0;
    ctx.font = '700 23px Inter, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = '#f97316';
    ctx.fillText('?', 84, y + 1.5);
  }
  ctx.restore();
}

const EYES = { white: '#ffffff', black: '#0b0f19' };

/**
 * @param {CanvasRenderingContext2D} ctx  Canvas vuông, đã đặt kích thước theo điểm ảnh thật.
 * @param {number} t  Thời gian tính bằng giây.
 * @param {object} o  mood, light, glow, gaze [x, y] trong -1..1, baseR, symbols, eyeColor (auto, white, black).
 *   `flow` là quãng đường sóng của vòng đã chạy; bỏ trống thì tính bằng t * speed.
 *   Chuyển động lấy từ LumiMotion: face (0..29), lid [ngang, dọc], squash, look [x, y, nghiêng], symbol, age.
 *   Riêng màn hình mở đầu: eyes (độ rõ của mắt), arc (phần vòng đã vẽ), wobble, pulse, sparkles.
 */
export function drawLumi(ctx, t, {
  mood = 'happy', light = true, speed = 0.65, flow = t * speed, glow = 1, gaze = [0, 0], baseR = 88, symbols = true, eyeColor = 'auto',
  face = -1, lid = [1, 1], squash = 0, look = [0, 0, 0], symbol = 1, age = Infinity,
  eyes = 1, arc = 1, wobble = 4.8, pulse = 0, sparkles = false,
} = {}) {
  const size = ctx.canvas.width;
  const s = size / 260;
  const tone = toneOf(mood);
  ctx.clearRect(0, 0, size, size);
  ctx.save();
  ctx.translate(size / 2, size / 2);
  ctx.scale(1 - squash * 0.85, 1 + squash * 0.85);
  ctx.translate(-size / 2, -size / 2);
  if (mood === 'done') drawDoneWaves(ctx, size, age);
  drawRing(ctx, size, t, { baseR, tone, light, flow, glow, wobble, arc, pulse, sparkles });
  ctx.restore();
  if (eyes <= 0.02) return;

  const ink = tone === 'frozen' ? (light ? '#0284c7' : '#bae6fd') : EYES[eyeColor] || (light ? EYES.black : EYES.white);
  const darkInk = ink === EYES.black;
  const sy = Math.sin(t * 1.5) > 0.968 ? 0.16 : 1;
  const curious = mood === 'curious';

  ctx.save();
  ctx.globalAlpha = eyes;
  ctx.translate(size / 2 + gaze[0] * (curious ? 18 : 14) * s, size / 2 + Math.sin(t * 2.2) * 2.8 * s + gaze[1] * (curious ? 14 : 10) * s);
  ctx.scale(s, s);
  ctx.fillStyle = ink;
  ctx.strokeStyle = ink;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.lineWidth = 4.6;
  ctx.shadowColor = tone === 'crimson' ? 'rgba(244,63,94,0.85)'
    : tone === 'amber' ? 'rgba(249,115,22,0.68)'
      : darkInk || tone === 'frozen' && light ? 'rgba(15,23,42,0.18)' : 'rgba(56,189,248,0.48)';
  ctx.shadowBlur = (darkInk ? 4 : 10 * glow) * s;
  // Ký hiệu ngoài vòng (dấu ?, chữ z) vẽ trước khi bóp mắt, để không giật theo nhịp chớp.
  if (symbols) drawOuterSymbol(ctx, t, mood, light, symbol);
  ctx.translate(look[0], look[1]);
  ctx.rotate(look[2] + (curious ? gaze[0] * 0.14 : 0));
  ctx.scale(lid[0] * (1 - squash * 0.7), Math.max(0.06, lid[1] * (1 + squash * 0.7)));

  if (face >= 0) {
    ctx.rotate(faceSway(face, t));
    drawItems(ctx, faceItems(face, t, sy, symbols ? symbol : 0), ink);
    ctx.restore();
    return;
  }
  switch (mood) {
    case 'red_lock': {
      const beat = 1 + Math.sin(t * 5.2) * 0.08;
      ctx.scale(beat, beat);
      ctx.lineWidth = 6.2;
      if (light) ctx.strokeStyle = '#e11d48';
      [-20, 20].forEach((x) => {
        ctx.beginPath();
        ctx.moveTo(x - 9, -9); ctx.lineTo(x + 9, 9);
        ctx.moveTo(x + 9, -9); ctx.lineTo(x - 9, 9);
        ctx.stroke();
      });
      break;
    }
    case 'done':
    case 'smile':
      arcs(ctx, 4, 9, true);
      break;
    case 'cute':
      arcs(ctx, 4, 9, true);
      ctx.fillStyle = 'rgba(251,146,60,0.72)';
      [-32, 32].forEach((x) => {
        ctx.beginPath();
        ctx.arc(x, 10, 5, 0, TAU);
        ctx.fill();
      });
      break;
    case 'zen':
      arcs(ctx, -1, 8.5, false);
      break;
    case 'sleepy': {
      const y = 2 + Math.sin(t * 1.4) * 2;
      pill(ctx, -24, y, 14, 8);
      pill(ctx, 10, y, 14, 8);
      break;
    }
    case 'sleep':
      arcs(ctx, 2, 8.5, false);
      break;
    case 'ask':
      pill(ctx, -24, -12 * sy, 13, 24 * sy);
      pill(ctx, 11, -8 * sy, 13, 16 * sy);
      break;
    case 'think': {
      const x = Math.sin(t * 2.1) * 6;
      pill(ctx, -24 + x, -10 * sy, 12, 18 * sy);
      pill(ctx, 12 + x, -15 * sy, 12, 23 * sy);
      break;
    }
    case 'wink':
      pill(ctx, -24, -11 * sy, 13, 22 * sy);
      ctx.beginPath();
      ctx.arc(17, 2, 9, 1.15 * Math.PI, 1.85 * Math.PI);
      ctx.stroke();
      break;
    case 'voice':
      for (let i = -1; i <= 1; i += 1) {
        const h = 14 + Math.abs(Math.sin(t * 6.5 + i * 1.2)) * 20;
        pill(ctx, i * 18 - 4.5, -h / 2, 9, h);
      }
      break;
    case 'infinite':
      drawInfinity(ctx, t, light);
      break;
    case 'freeze':
      pill(ctx, -22, -7, 12, 14);
      pill(ctx, 10, -7, 12, 14);
      break;
    case 'pause':
      pill(ctx, -23, -22, 14, 44);
      pill(ctx, 9, -22, 14, 44);
      break;
    case 'resume':
      ctx.translate(4 + Math.sin(t * 5) * 2.5, 0);
      ctx.lineWidth = 7.5;
      ctx.beginPath();
      ctx.moveTo(-18, -21);
      ctx.lineTo(22, 0);
      ctx.lineTo(-18, 21);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      break;
    case 'curious':
      pill(ctx, -25, -13 * sy, 14, 26 * sy);
      pill(ctx, 11, -11 * sy, 13, 22 * sy);
      if (sy === 1) {
        ctx.fillStyle = light ? '#38bdf8' : '#fb923c';
        [[-18 + gaze[0] * 2.2, -5 + gaze[1] * 1.7, 2.4], [17.5 + gaze[0] * 2.2, -4 + gaze[1] * 1.7, 2.1]].forEach((p) => {
          ctx.beginPath();
          ctx.arc(...p, 0, TAU);
          ctx.fill();
        });
      }
      break;
    default: {
      // happy, blink_calm, look_left, agent_timer khi không theo chuỗi nét mặt
      const x = mood === 'look_left' ? -7 : 0;
      pill(ctx, -24 + x, -12 * sy, 13, 24 * sy);
      pill(ctx, 11 + x, -12 * sy, 13, 24 * sy);
    }
  }
  ctx.restore();
}
