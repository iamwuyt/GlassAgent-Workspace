// Bảng nhỏ mở từ icon ở khay hệ thống: Lumi, việc đang làm, độ trễ LAN và vài nút. electron/main.js gửi trạng thái sang.
import { drawLumi } from './lumi/drawLumi';
import { LumiMotion } from './lumi/faces.mjs';

const $ = (id) => document.getElementById(id);
const shell = window.glassElectron;
const ctx = document.querySelector('canvas').getContext('2d');
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const motion = new LumiMotion(performance.now());
let state = { text: 'Lumi đang rảnh', look: 'light', eyes: 'auto', mood: null };

export function show(next) {
  state = { ...state, ...next };
  document.body.className = `${state.look === 'light' ? '' : 'dark'} ${state.acrylic ? 'acrylic' : ''}`;
  $('name').textContent = `GlassAgent ${state.version || ''}`.trim();
  $('text').textContent = state.text;
  $('lan').textContent = state.lan || 'Chưa có điện thoại nào kết nối';
  $('lan').style.color = state.lan ? '' : 'inherit';
  $('pause').textContent = state.paused ? 'Tiếp tục' : 'Tạm dừng';
  $('pause').dataset.act = state.paused ? 'resume' : 'pause';
  $('pause').disabled = !state.paused && !state.canPause;
  $('stop').disabled = !state.running;
  if (still) paint(0);
}

function paint(now) {
  motion.step(now, state.mood, false, new Date().getHours());
  drawLumi(ctx, still ? 0 : now / 1000, {
    mood: still ? state.mood || 'happy' : motion.mood, face: still ? -1 : motion.face, light: state.look === 'light', eyeColor: state.eyes, symbols: false,
    flow: motion.flow, lid: still ? [1, 1] : [motion.lidX, motion.lidY], squash: motion.squash, look: [motion.lookX, motion.lookY, motion.tilt], age: motion.age,
  });
}

function loop(now) {
  if (!document.hidden) paint(now);
  requestAnimationFrame(loop);
}

document.querySelector('nav').addEventListener('click', (e) => {
  const act = e.target.closest('button')?.dataset.act;
  if (act) shell?.trayAction(act);
});
window.addEventListener('keydown', (e) => { if (e.key === 'Escape') window.blur(); });
shell?.onTrayState(show);
show({});
if (!still) requestAnimationFrame(loop);
