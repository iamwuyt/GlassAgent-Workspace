import test from 'node:test';
import assert from 'node:assert/strict';
import { duration, filterLog, stepLabel, stepRows, summarize, summaryText } from '../src/runLog.mjs';

const step = (n, ts, tier = 'green', more = {}) => ({ kind: 'step', n, ts, tier, status: 'ok', ms: 100, title: `Việc ${n}`, ...more });
const LOG = [
  { kind: 'run', ts: 0, title: 'Việc A' }, step(1, 1000), step(2, 5000, 'orange', { status: 'denied' }), { kind: 'end', ts: 60000, status: 'done', steps: 2 },
  { kind: 'run', ts: 900000, title: 'Việc B' }, step(1, 901000, 'green', { status: 'error', result: 'Không mở được' }),
];

test('tổng thời gian không tính khoảng nghỉ giữa hai lượt, lượt đang chạy tính tới lúc này', () => {
  assert.equal(summarize(LOG, 910000, true).ms, 70000);
  assert.equal(summarize(LOG, 9e9, false).ms, 61000); // app tắt giữa chừng: tính tới bước cuối
  assert.deepEqual(summarize(LOG, 0, false).tiers, { green: 2, orange: 1 });
  assert.equal(duration(258000), '04m 18s');
});

test('lọc theo tầng chỉ giữ tên những lượt chạy còn bước', () => {
  assert.deepEqual(filterLog(LOG, 'orange').map((e) => e.title), ['Việc A', 'Việc 2']);
  assert.equal(filterLog(LOG, 'red').length, 0);
  assert.equal(filterLog(LOG, 'all').length, LOG.length);
});

test('chi tiết ghi tọa độ chuẩn hóa, tóm tắt nêu bước hỏng', () => {
  assert.deepEqual(stepRows(step(1, 0, 'orange', { detail: { x: 0.5, y: 0.123 } }))[0], ['Tọa độ', '(0.500, 0.123)']);
  assert.equal(stepLabel(LOG[2]), 'Tầng Cam · Bị từ chối');
  const text = summaryText('Đơn hàng', LOG, 0, false);
  assert.match(text, /3 bước, tổng thời gian 01m 01s, 1 lỗi/);
  assert.match(text, /Không mở được/);
});
