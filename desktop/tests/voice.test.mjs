import test from 'node:test';
import assert from 'node:assert/strict';
import { encodeWav } from '../src/lumi/voice.mjs';

test('WAV đúng phần đầu, 16 kHz một kênh và không tràn số', () => {
  const v = new DataView(encodeWav(new Float32Array([0, 1, -1, 2])));
  const word = (at) => String.fromCharCode(...[0, 1, 2, 3].map((i) => v.getUint8(at + i)));
  assert.deepEqual([word(0), word(8), word(36)], ['RIFF', 'WAVE', 'data']);
  assert.deepEqual([v.getUint16(22, true), v.getUint32(24, true), v.getUint32(40, true), v.byteLength], [1, 16000, 8, 52]);
  assert.deepEqual([0, 1, 2, 3].map((i) => v.getInt16(44 + i * 2, true)), [0, 32767, -32767, 32767]);
});
