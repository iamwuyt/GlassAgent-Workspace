// Cảnh ghép máy. lanScene.json là bảng đối chiếu cho Android và iPhone:
// UPDATE_FACES=1 node --test tests/lanScene.test.mjs rồi chép sang repo glassagent-android/lumi-doi-chieu/.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { LAN_H, LAN_W, lanScene } from '../src/lumi/lanScene.mjs';

const FILE = new URL('../src/lumi/lanScene.json', import.meta.url);
const round = (x) => (typeof x === 'number' ? Math.round(x * 1e4) / 1e4 + 0 : x);
const flat = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, round(v)]));
const table = () => [2, 3, 5].flatMap((count) => [0, 0.4, 1.3, 2.4, 3.2, 5, 9.7].map((e) => {
  const s = lanScene(count, e);
  return { count, e, ...flat(s), lumis: s.lumis.map(flat) };
}));

test('Hai Lumi không chồng lên nhau, cả cảnh nằm trong khung và không nhảy cóc', () => {
  for (const count of [2, 3, 4, 5]) {
    let prev = null;
    for (let e = 0; e < 12; e += 1 / 60) {
      const { lumis } = lanScene(count, e);
      lumis.forEach((l, i) => {
        assert.ok(l.x - l.size / 2 > 0 && l.x + l.size / 2 < LAN_W && l.y - l.size / 2 > 40 && l.labelY < LAN_H, `${count} máy, giây ${e}`);
        if (prev) assert.ok(Math.hypot(l.x - prev[i].x, l.y - prev[i].y) < 16, `${count} máy nhảy cóc ở giây ${e}`);
      });
      if (count === 2) assert.ok(lumis[1].x - lumis[0].x >= 276 - 1e-6);
      prev = lumis;
    }
  }
});

test('Quá 5 máy vẫn vẽ 5 Lumi', () => assert.equal(lanScene(9, 1).lumis.length, 5));

test('Bảng đối chiếu cho Android và iPhone khớp công thức', () => {
  if (process.env.UPDATE_FACES || !existsSync(FILE)) writeFileSync(FILE, `${JSON.stringify(table())}\n`);
  assert.deepEqual(JSON.parse(readFileSync(FILE)), table());
});
