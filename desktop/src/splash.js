// Cửa sổ chào trong lúc chờ backend khởi động. electron/main.js truyền màu và tên qua địa chỉ trang.
import { drawLumi } from './lumi/drawLumi';

const params = new URLSearchParams(location.search);
const look = params.get('look') || 'light';
const name = params.get('name') || '';
const hello = document.getElementById('hello');
document.body.className = look;
if (name) hello.textContent = `Chào ${name}, Lumi đang chuẩn bị`;
// Lần đầu chạy, Windows phải giải nén và quét tệp nên có thể mất nửa phút.
setTimeout(() => { hello.textContent = 'Lần mở đầu tiên có thể mất đến nửa phút'; }, 6000);

const ctx = document.querySelector('canvas').getContext('2d');
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const paint = (now) => {
  const blink = still ? 0 : Math.max(0, 1 - Math.max(0, now - 420) / 160); // mở mắt ở mốc 420 ms
  drawLumi(ctx, still ? 0 : now / 1000, { mood: 'happy', light: look === 'light', lid: [1 + blink * 0.14, 1 - blink * 0.92] });
  if (!still) requestAnimationFrame(paint);
};
requestAnimationFrame(paint);
