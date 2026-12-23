// Nhịp thở 4-7-8 và bài tập theo hiệp.
import test from 'node:test';
import assert from 'node:assert/strict';
import { READY_SEC, breathAt, stretchAt, workoutAt } from '../src/lumi/calm.mjs';

test('thở 4-7-8 ba vòng rồi hết', () => {
  const said = [0, 3.9, 4, 10.9, 11, 18.9, 19, 56.9].map((s) => { const b = breathAt(s); return `${b.round} ${b.label} ${b.left}`; });
  assert.deepEqual(said, ['1 Hít vào 4', '1 Hít vào 1', '1 Giữ hơi 7', '1 Giữ hơi 1', '1 Thở ra 8', '1 Thở ra 1', '2 Hít vào 4', '3 Thở ra 1']);
  assert.equal(breathAt(57), null);
  assert.equal(breathAt(7).size, 1);
  for (let s = 0; s < 56.9; s += 0.05) assert.ok(Math.abs(breathAt(s + 0.05).size - breathAt(s).size) < 0.05, `giật ở ${s}`);
});

test('bài tập: chuẩn bị, tập, nghỉ, hiệp cuối không nghỉ', () => {
  const plan = { work: 30, rest: 15, rounds: 2 };
  const at = (s) => { const w = workoutAt(s, plan); return w && `${w.kind} ${w.round} ${w.left}`; };
  assert.equal(at(0), `ready 1 ${READY_SEC}`);
  assert.deepEqual([0, 29.5, 30, 45, 74.9].map((s) => at(READY_SEC + s)), ['work 1 30', 'work 1 1', 'rest 1 15', 'work 2 30', 'work 2 1']);
  assert.equal(at(READY_SEC + 75), null);
});

test('giãn cơ: lần lượt từng động tác rồi hết', () => {
  const plan = { moves: ['Nghiêng đầu', 'Xoay vai'], sec: 15 };
  assert.deepEqual([0, 14.9, 15].map((s) => { const m = stretchAt(s, plan); return `${m.round} ${m.label} ${m.left}`; }), ['1 Nghiêng đầu 15', '1 Nghiêng đầu 1', '2 Xoay vai 15']);
  assert.equal(stretchAt(30, plan), null);
});
