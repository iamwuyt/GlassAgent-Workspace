import assert from 'node:assert/strict';
import { test } from 'node:test';
import { holdHintDone, resetHoldHint, showHoldHint } from '../src/lumi/holdHint.mjs';

const memory = () => {
  const kept = new Map();
  return { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v) };
};
const reopen = (store) => { resetHoldHint(); return showHoldHint(store); };

test('nhắc giữ nút để nói ở ba lần mở app đầu tiên', () => {
  const store = memory();
  assert.deepEqual([reopen(store), reopen(store), reopen(store), reopen(store)], [true, true, true, false]);
});

test('đã nói thử một lần thì không nhắc nữa', () => {
  const store = memory();
  assert.equal(reopen(store), true);
  holdHintDone(store);
  assert.equal(showHoldHint(store), false);
  assert.equal(reopen(store), false);
});

test('không có bộ nhớ thì vẫn nhắc', () => {
  assert.equal(reopen({ getItem() { throw new Error('bị chặn'); } }), true);
});
