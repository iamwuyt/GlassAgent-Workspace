import { LumiMotion } from './faces.mjs';
import { drawLumi } from './drawLumi';

const SIZE = 1000;

/** Vẽ Lumi đang cười, nền trong suốt. Trả về Blob PNG 1000 x 1000. */
export function lumiPortrait({ light, eyeColor }) {
  const canvas = document.createElement('canvas');
  canvas.width = SIZE;
  canvas.height = SIZE;
  const still = new LumiMotion(0);
  still.step(0, 'smile', false, 12);
  drawLumi(canvas.getContext('2d'), 0, { mood: 'smile', face: still.face, light, eyeColor, symbols: false, gaze: [0, 0] });
  return new Promise((resolve, reject) => canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('Không vẽ được ảnh Lumi.'))), 'image/png'));
}
