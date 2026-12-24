const test = require('node:test');
const assert = require('node:assert/strict');
const { nextDelay, WINDOW_MS } = require('./backendGuard');

test('Bật lại tối đa ba lần trong 10 phút, lần sau chờ lâu hơn lần trước', () => {
  const now = 1e9;
  assert.equal(nextDelay([], now), 800);
  assert.equal(nextDelay([now - 5], now), 3000);
  assert.equal(nextDelay([now - 9, now - 5], now), 8000);
  assert.equal(nextDelay([now - 9, now - 5, now - 1], now), null);
  assert.equal(nextDelay([now - WINDOW_MS - 1, now - WINDOW_MS - 2, now - 1], now), 3000);
});
