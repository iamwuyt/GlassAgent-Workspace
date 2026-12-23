import assert from 'node:assert/strict';
import test from 'node:test';
import { NO_TIMERS, chipsFor, lengthText, miniClock, ringNote, timerRows } from '../src/lumi/timers.mjs';

const NOW = new Date(2026, 11, 23, 14, 0, 0).getTime();
const at = (sec) => NOW + sec * 1000;

test('độ dài viết gọn, có giờ khi từ một giờ trở lên', () => {
  assert.deepEqual([65000, 3605000, -5].map(lengthText), ['01:05', '1:00:05', '00:00']);
});

test('chuông đang kêu đứng đầu, đếm ngược theo giây, báo thức theo giờ', () => {
  const timers = {
    items: [{ id: 'a', kind: 'focus', label: 'Phiên tập trung', at: at(90) }, { id: 'b', kind: 'alarm', label: 'Báo thức', at: at(16.5 * 3600) }],
    stopwatch: at(-5),
    ringing: [{ id: 'c', kind: 'reminder', label: 'Uống nước', at: at(0) }],
  };
  assert.deepEqual(timerRows(timers, NOW).map((r) => [r.label, r.value]), [
    ['Uống nước', 'Tới giờ rồi'], ['Bấm giờ', '00:05'], ['Phiên tập trung', '01:30'], ['Báo thức', '06:30 ngày 24/12'],
  ]);
  assert.deepEqual(miniClock(timers, NOW), { title: 'Phiên tập trung', time: '01:30' });
  assert.equal(miniClock(NO_TIMERS, NOW), null);
});

test('lời nhắc bị lỡ thì nói rõ là đã lỡ', () => {
  assert.match(ringNote({ kind: 'alarm', label: 'Báo thức', at: at(-7200), late: true }, NOW).body, /12:00/);
  assert.equal(ringNote({ kind: 'reminder', label: 'gọi khách', at: NOW }, NOW).body, 'gọi khách');
});

test('gợi ý đổi theo buổi và theo việc có nối điện thoại', () => {
  const chips = { morning: [['A', 'a']], afternoon: [['B', 'b']], evening: [['C', 'c']], alone: ['D', 'd'], linked: ['E', 'e'] };
  assert.deepEqual(chipsFor(chips, 'morning', false).map((c) => c.label), ['A', 'D']);
  assert.deepEqual(chipsFor(chips, 'night', true), [{ label: 'C', say: 'c' }, { label: 'E', say: 'e' }]);
  assert.deepEqual(chipsFor(chips, 'morning', false, [['1', '1'], ['2', '2'], ['3', '3']]).map((c) => c.label), ['1', '2', '3', 'A']);
  assert.deepEqual(chipsFor(null, 'morning', false), []);
});
