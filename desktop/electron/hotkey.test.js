const test = require('node:test');
const assert = require('node:assert/strict');
const { clean, hold, release } = require('./hotkey');

/** Windows giả: `taken` là các phím app khác đang giữ. */
function windows(...taken) {
  const mine = new Map();
  return { mine, register: (a, fn) => { if (taken.includes(a) || mine.has(a)) return false; mine.set(a, fn); return true; }, unregister: (a) => mine.delete(a) };
}

test('Chỉ nhận tổ hợp có Ctrl, Alt hoặc Win, và không trùng phím của app', () => {
  assert.equal(clean('Alt+Space'), 'Alt+Space');
  assert.equal(clean('Shift + Alt + L'), 'Alt+Shift+L');
  for (const bad of ['', 'L', 'Shift+L', 'Ctrl+Alt+K', 'Ctrl+Shift+G', 'Ctrl+Enter', 'Foo+L', 'Ctrl+']) assert.equal(clean(bad), '', bad);
});

test('Phím bị app khác giữ thì dùng phím dự phòng', () => {
  const free = windows();
  assert.equal(hold(free, 'Alt+Space', () => {}), 'Alt+Space');
  const copilot = windows('Alt+Space');
  assert.equal(hold(copilot, 'Alt+Space', () => {}), 'Ctrl+Alt+Space');
  assert.deepEqual([...copilot.mine.keys()], ['Control+Alt+Space']);
  assert.equal(hold(windows('Alt+Space', 'Control+Alt+Space'), 'Alt+Space', () => {}), '');
  assert.equal(hold(windows(), 'hỏng', () => {}), 'Alt+Space');
});

test('Đổi phím: nhả phím cũ rồi giữ phím mới', () => {
  const w = windows();
  const old = hold(w, 'Win+J', () => {});
  release(w, old);
  assert.equal(hold(w, 'Ctrl+Alt+L', () => {}), 'Ctrl+Alt+L');
  assert.deepEqual([...w.mine.keys()], ['Control+Alt+L']);
});
