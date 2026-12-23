// Kiểm thử 30 nét mặt và chuyển động của Lumi, đồng thời giữ faces.json khớp công thức cho Android và iPhone đối chiếu.
// Sửa công thức thì chạy: UPDATE_FACES=1 node --test tests/faces.test.mjs rồi chép faces.json sang repo glassagent-android/lumi-doi-chieu/.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { CHAINS, FACE_NAMES, LumiMotion, SLEEP_AFTER, faceItems, faceSway, lidAt } from '../src/lumi/faces.mjs';

const FILE = new URL('../src/lumi/faces.json', import.meta.url);
const round = (x) => Math.round(x * 1e4) / 1e4 + 0;

function table() {
  const poses = [];
  for (let face = 0; face < 30; face += 1) {
    for (const [t, open, sym] of [[0.4, 1, 1], [1.7, 0.16, 0.5], [3.3, 1, 0]]) {
      poses.push({ face, t, open, sym, sway: round(faceSway(face, t)), items: faceItems(face, t, open, sym).map((i) => ({ k: i.k, c: i.c, a: round(i.a), n: i.n.map(round), ...(i.s ? { s: i.s } : {}) })) });
    }
  }
  return { chains: CHAINS, lids: [0, 40, 94, 95, 120, 180, 240, 250].map((ms) => ({ ms, x: round(lidAt(ms)[0]), y: round(lidAt(ms)[1]) })), poses };
}

test('Đủ 30 nét, mỗi nét nằm đúng một chuỗi', () => {
  assert.equal(FACE_NAMES.length, 30);
  assert.deepEqual(CHAINS.flat().sort((a, b) => a - b), [...Array(30).keys()]);
});

test('Mọi hình nằm gọn trong vòng và là số thật', () => {
  for (let face = 0; face < 30; face += 1) {
    for (let t = 0; t < 12; t += 0.13) {
      for (const { k, n } of faceItems(face, t)) {
        assert.ok(n.every(Number.isFinite), `nét ${face}`);
        const reach = k === 'pill' ? Math.hypot(Math.max(Math.abs(n[0]), Math.abs(n[0] + n[2])), Math.max(Math.abs(n[1]), Math.abs(n[1] + n[3]))) : Math.hypot(n[0], n[1]);
        if (k !== 'line' && k !== 'poly') assert.ok(reach < 60, `nét ${face} chạm vòng: ${reach}`);
      }
    }
  }
});

test('Bảng đối chiếu cho Android và iPhone khớp công thức', () => {
  if (process.env.UPDATE_FACES || !existsSync(FILE)) writeFileSync(FILE, `${JSON.stringify(table())}\n`);
  assert.deepEqual(JSON.parse(readFileSync(FILE)), table());
});

test('Lúc rảnh Lumi đổi nét sau 3 đến 6 giây, đi hết chuỗi rồi sang chuỗi khác', () => {
  const m = new LumiMotion(0, () => 0.5);
  const seen = [];
  const at = [];
  for (let now = 0; now < 120000; now += 16) {
    m.wake(now);
    m.step(now);
    if (seen.at(-1) !== m.face) { seen.push(m.face); at.push(now); }
  }
  assert.deepEqual(seen.slice(0, 8), CHAINS[1]);
  assert.ok(!CHAINS[1].includes(seen[8]));
  at.slice(2).forEach((t, i) => assert.ok(t - at[i + 1] >= 3000 && t - at[i + 1] <= 6100, `giữ nét ${t - at[i + 1]} ms`));
});

test('Agent đang chạy thì không rơi vào chuỗi buồn ngủ', () => {
  let n = 0;
  const m = new LumiMotion(0, () => ((n += 0.37) % 1));
  for (let now = 0; now < 400000; now += 50) {
    m.step(now, 'agent_timer');
    assert.ok(!CHAINS[0].includes(m.face));
  }
});

test('Đổi nét lúc mắt đang khép, co giãn nhẹ rồi trở lại bình thường', () => {
  const m = new LumiMotion(0);
  m.step(0, 'ask');
  m.step(90, 'ask');
  assert.equal(m.mood, 'idle');
  assert.ok(m.lidY < 0.25);
  m.step(100, 'ask');
  assert.equal(m.mood, 'ask');
  let most = 0;
  for (let now = 116; now < 1500; now += 16) { m.step(now, 'ask'); most = Math.max(most, Math.abs(m.squash)); }
  assert.ok(most > 0.01 && most < 0.2, `co giãn ${most}`);
  assert.ok(Math.abs(m.squash) < 0.002 && m.lidY === 1 && m.symbol === 1);
});

test('Màn hình 60 Hz và 120 Hz cho cùng một chuyển động', () => {
  const run = (dt) => { const m = new LumiMotion(0, () => 0.5); for (let now = 0; now <= 3000 + 1e-6; now += dt) m.step(now, 'voice'); return m; };
  const [a, b] = [run(1000 / 60), run(1000 / 120)];
  assert.ok(Math.abs(a.flow - b.flow) < 0.05 && Math.abs(a.speed - b.speed) < 0.01);
});

test('Để yên 5 phút thì Lumi ngủ, có người thì thức', () => {
  const m = new LumiMotion(0);
  m.step(SLEEP_AFTER + 1);
  m.step(SLEEP_AFTER + 200);
  assert.equal(m.mood, 'sleep');
  m.wake(SLEEP_AFTER + 300);
  m.step(SLEEP_AFTER + 300);
  m.step(SLEEP_AFTER + 500);
  assert.equal(m.mood, 'idle');
});

test('yêu cầu đổi nét: luôn ra nét khác, về nghỉ thì là nét thư thái', () => {
  const m = new LumiMotion(0, () => 0);
  const settle = (from) => { for (let t = from; t < from + 600; t += 16) m.step(t); };
  settle(0);
  const before = m.face;
  m.jump(600);
  settle(616);
  assert.notEqual(m.face, before);
  m.jump(1300, true);
  settle(1316);
  assert.equal(m.face, 18);
});

test('Xong việc, cảnh báo và chạm vào thì nảy rõ hơn đổi nét thường, rồi về yên', () => {
  const peak = (mood, tap) => {
    const m = new LumiMotion(0, () => 0.5);
    for (let now = 0; now <= 2000; now += 16) m.step(now, 'voice');
    if (tap) m.kick();
    let top = 0;
    for (let now = 2016; now <= 5000; now += 16) {
      m.step(now, mood);
      top = Math.max(top, Math.abs(m.squash));
    }
    assert.ok(Math.abs(m.squash) < 0.005, `${mood} chưa về yên`);
    return top;
  };
  const calm = peak('think');
  for (const mood of ['done', 'ask', 'red_lock']) assert.ok(peak(mood) > calm * 2, mood);
  assert.ok(peak('voice', true) > calm * 2);
});
