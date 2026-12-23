// Kiểm thử đoạn mở đầu và hướng dẫn 8 bước của Lumi: đủ nội dung, chuyển động liền mạch, đúng quy tắc chữ.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { beatAt, introPose, pickIntro } from '../src/lumi/introPose.mjs';

const read = (name) => JSON.parse(readFileSync(new URL(`../src/lumi/${name}.json`, import.meta.url)));
const intros = read('intros');
const steps = read('tour');
const sounds = read('sounds');
const drawn = readFileSync(new URL('../src/lumi/drawLumi.js', import.meta.url), 'utf8');

test('Đủ 5 đoạn mở đầu, dài 6,5 đến 8,5 giây, lời thoại theo thứ tự', () => {
  assert.deepEqual(intros.map((i) => i.id), ['minimal', 'dynamic', 'cute', 'cinematic', 'interactive']);
  for (const intro of intros) {
    assert.ok(intro.sec >= 6.5 && intro.sec <= 8.5, `${intro.id} dài ${intro.sec} giây`);
    assert.equal(intro.beats[0].at, 0);
    intro.beats.forEach((b, i) => {
      assert.ok(i === 0 || b.at > intro.beats[i - 1].at);
      assert.ok(b.at < intro.sec);
      assert.equal(beatAt(intro.beats, b.at), i);
    });
  }
});

test('Lumi luôn nằm trong khung và không giật hình giữa hai khung liên tiếp', () => {
  for (const { id, sec } of intros) {
    let before = null;
    for (let e = 0; e <= sec; e += 1 / 60) {
      const p = introPose(id, e);
      for (const [name, value] of Object.entries(p)) assert.ok(typeof value === 'boolean' || Number.isFinite(value), `${id} ${name} ở giây ${e}`);
      assert.ok(p.scaleX > 0.3 && p.scaleX < 1.2 && p.scaleY > 0.3 && p.scaleY < 1.2, `${id} co giãn quá mức ở giây ${e}`);
      assert.ok(Math.abs(p.y) <= 45 && p.eyes >= 0 && p.eyes <= 1 && p.arc >= 0 && p.arc <= 1);
      if (before) {
        assert.ok(Math.abs(p.scaleY - before.scaleY) < 0.04, `${id} giật cỡ ở giây ${e.toFixed(2)}`);
        assert.ok(Math.abs(p.y - before.y) < 6, `${id} giật vị trí ở giây ${e.toFixed(2)}`);
      }
      before = p;
    }
  }
});

test('Chọn ngẫu nhiên, không lặp đoạn vừa xem', () => {
  for (const last of [null, ...intros.map((i) => i.id)]) {
    const seen = new Set([0, 0.2, 0.4, 0.6, 0.8, 0.999].map((r) => pickIntro(intros, last, () => r).id));
    assert.ok(!seen.has(last));
    assert.equal(seen.size, last ? 4 : 5);
  }
});

test('Hướng dẫn có 8 bước; tiếng, nhạc và nét mặt đều có thật', () => {
  assert.equal(steps.length, 8);
  const text = JSON.stringify(sounds);
  const parts = [...intros.flatMap((i) => i.beats), ...steps];
  for (const { sfx, mood } of parts) {
    assert.ok(text.includes(`"${sfx}"`), `thiếu tiếng ${sfx}`);
    assert.ok(drawn.includes(mood), `thiếu nét mặt ${mood}`);
  }
  for (const { track } of intros) assert.ok(text.includes(`"${track}"`), `thiếu nhạc ${track}`);
});

test('Chữ dùng "và", không có "&", không biểu tượng cảm xúc', () => {
  const words = [...intros.flatMap((i) => [i.button, ...i.beats.flatMap((b) => [b.title, b.sub])]), ...steps.flatMap((s) => [s.title, s.body, s.tip])];
  for (const w of words) {
    assert.ok(w.trim());
    assert.doesNotMatch(w, /&|\p{Extended_Pictographic}/u);
  }
});
