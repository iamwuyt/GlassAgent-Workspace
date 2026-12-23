// Kiểm thử bộ âm thanh của Lumi: đủ 40 hiệu ứng và 10 bản nhạc, phát một lần, tắt là im.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { CHIME } from '../src/lumi/calm.mjs';
import { createSound } from '../src/lumi/soundEngine.mjs';

const data = JSON.parse(readFileSync(new URL('../src/lumi/sounds.json', import.meta.url)));

function fakeContext() {
  const started = [];
  const param = () => ({ setValueAtTime() {}, exponentialRampToValueAtTime(v) { assert.ok(v > 0, 'dốc mũ không được về 0'); } });
  const node = () => ({ frequency: param(), detune: param(), gain: param(), Q: param(), connect: (n) => n });
  const source = () => {
    const s = { ...node(), start(t) { s.from = t; started.push(s); }, stop(t) { s.until = t ?? 0; } };
    return s;
  };
  return {
    started, currentTime: 0, sampleRate: 8000, state: 'running', destination: {},
    createOscillator: source, createBufferSource: source, createGain: node, createBiquadFilter: node,
    createBuffer: (_, n) => ({ getChannelData: () => new Float32Array(n) }),
  };
}

function setup(options) {
  const ctx = fakeContext();
  const sound = createSound(data, () => ctx);
  sound.configure({ enabled: true, ...options });
  return { ctx, sound };
}

test('đủ 40 hiệu ứng và 10 bản nhạc', () => {
  assert.equal(Object.keys(data.sfx).length, 40);
  assert.equal(Object.keys(data.tracks).length, 10);
});

for (const timbre of ['glass', 'water', 'minimal']) {
  test(`mọi tiếng đều phát được và tự kết thúc, chất âm ${timbre}`, () => {
    for (const [kind, list] of [['sfx', data.sfx], ['track', data.tracks]]) {
      for (const [id, s] of Object.entries(list)) {
        const { ctx, sound } = setup({ timbre });
        assert.equal(sound[kind](id), true, id);
        assert.ok(ctx.started.length > 0, id);
        for (const n of ctx.started) {
          assert.ok(!n.loop, id);
          assert.ok(n.until > n.from && n.until <= s.sec + 1, `${id} kéo dài ${n.until} giây`);
        }
      }
    }
  });
}

test('tắt âm thanh hoặc âm lượng 0 thì im', () => {
  const off = setup({ enabled: false });
  assert.equal(off.sound.sfx('done'), false);
  const mute = setup({ musicVolume: 0 });
  assert.equal(mute.sound.track('sunset'), false);
  assert.equal(mute.sound.sfx('done'), true);
  assert.equal(mute.sound.sfx('khong-co'), false);
});

test('bản nhạc mới thay bản đang phát, tiếng gọi dồn chỉ phát một lần', () => {
  const { ctx, sound } = setup();
  sound.track('dawn');
  const first = [...ctx.started];
  sound.track('sunset');
  assert.ok(first.every((n) => n.until === 0));
  assert.equal(sound.sfx('done'), true);
  assert.equal(sound.sfx('done'), false);
});

test('tiếng nền phát mãi tới khi tắt, chuông gọi đích danh vẫn kêu khi tắt tiếng app', () => {
  const { ctx, sound } = setup({ enabled: false });
  assert.equal(sound.noise('rain'), true);
  const rain = ctx.started[0];
  assert.ok(rain.loop && rain.until === undefined);
  assert.equal(sound.noise('white'), true); // đổi loại thì tiếng cũ dừng
  assert.equal(rain.until, 0);
  sound.stop(); // tắt tiếng app không tắt tiếng mưa người dùng đang nghe
  assert.equal(ctx.started[1].until, undefined);
  assert.equal(sound.noise('off'), false);
  assert.equal(ctx.started[1].until, 0);
  assert.equal(sound.ring(CHIME), true);
});

test('máy đếm nhịp lặp một ô nhịp, đổi tốc độ thì nhịp cũ dừng', () => {
  const { ctx, sound } = setup({ enabled: false });
  assert.equal(sound.beat(90), true);
  const slow = ctx.started[0];
  assert.ok(slow.loop && slow.until === undefined);
  assert.equal(sound.beat(120), true);
  assert.equal(slow.until, 0);
  assert.equal(sound.beat(), false);
  assert.equal(ctx.started[1].until, 0);
});
