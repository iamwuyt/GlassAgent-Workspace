import test from 'node:test';
import assert from 'node:assert/strict';
import { IDLE, clockText, desktopRunId, isLive, reduceRun, runBadge, sessionMode, syncRuns } from '../src/runs.mjs';

const play = (events, run = IDLE) => events.reduce((r, e, i) => reduceRun(r, e, 1000 * (i + 1)), run);
const quota = { kind: 'quota', provider: 'groq', title: 'Groq hết lượt', body: 'Chờ một chút.' };

test('một lượt chạy bình thường: bắt đầu, từng bước, xong', () => {
  const run = play([
    { type: 'run_started', chat_mode: 'agent', time_limit_sec: 60 },
    { type: 'status', status: 'running', message: 'Mở Chrome', phase: 'Hành động' },
    { type: 'status', status: 'running', message: 'Mở Chrome' },
    { type: 'timer_tick', remaining_sec: 42 },
  ]);
  assert.equal(isLive(run), true);
  assert.equal(run.remaining, 42);
  assert.deepEqual(run.steps.map((s) => s.done), [true, false]); // câu trạng thái lặp lại không thành bước mới
  const end = reduceRun(run, { type: 'run_finished' }, 9000);
  assert.equal(end.status, 'idle');
  assert.equal(end.broken, false);
  assert.ok(end.steps.every((s) => s.done));
});

test('không giới hạn thời gian: đồng hồ hiện vô cực, không về 00:00', () => {
  const run = play([{ type: 'run_started', chat_mode: 'agent', time_limit_sec: 0 }]);
  assert.equal(run.remaining, null);
  assert.equal(clockText(reduceRun(run, { type: 'timer_tick', remaining_sec: null }, 2).remaining), '∞');
  assert.equal(clockText(3600), '60:00');
  assert.equal(clockText(0), '00:00');
});

test('hết lượt thì tạm dừng, chạy lại được thì thẻ lỗi biến mất', () => {
  let run = play([{ type: 'run_started' }, { type: 'quota_paused', problem: quota }]);
  assert.equal(run.status, 'paused_quota');
  assert.equal(run.problem.paused, true);
  run = reduceRun(run, { type: 'status', status: 'running', retrying: true }, 1);
  assert.equal(run.problem.retrying, true);
  run = reduceRun(run, { type: 'ai_recovered' }, 1);
  assert.equal(run.problem, null);
});

test('lỗi rồi kết thúc: giữ thẻ lỗi và ghi nhận lượt này hỏng', () => {
  const run = play([{ type: 'run_started' }, { type: 'error', message: 'Sai key', problem: { ...quota, kind: 'auth' } }, { type: 'run_finished' }]);
  assert.equal(run.status, 'idle');
  assert.equal(run.broken, true);
  assert.equal(run.problem.kind, 'auth');
  assert.equal(run.text, 'Sai key');
});

test('nối lại backend: phiên không còn chạy được trả về nghỉ, phiên chờ duyệt lấy lại lời xin duyệt', () => {
  const old = { a: play([{ type: 'run_started' }]), b: IDLE };
  const next = syncRuns(old, [{ session_id: 'b', status: 'awaiting_approval', chat_mode: 'agent', approval: { step: 4, description: 'Gửi email' } }]);
  assert.equal(isLive(next.a), false);
  assert.equal(next.b.status, 'waiting_approval');
  assert.equal(desktopRunId(next), 'b');
  assert.deepEqual(runBadge(next.b), ['Chờ duyệt · Bước 4', 'ask']);
});

test('phiên cũ chưa lưu chế độ thì đoán từ tin nhắn', () => {
  assert.equal(sessionMode({ mode: 'image_gen' }), 'image_gen');
  assert.equal(sessionMode({ messages: [{ role: 'user', content: 'chào' }] }), 'chat');
  assert.equal(sessionMode({ messages: [{ role: 'agent', agent: 'coord', agentName: 'Điều phối' }] }), 'agent');
  assert.equal(sessionMode({ messages: [{ role: 'agent', agent: 'coord', agentName: 'Lumi' }] }), 'chat');
  assert.equal(sessionMode({ messages: [{ role: 'assistant', artifact: { type: 'web' } }] }), 'web_builder');
});

test('Tầng Đỏ và Smart Stop giữ lý do tới khi chạy tiếp', () => {
  const guard = { kind: 'red', title: 'Lumi không tự làm bước này', body: 'Bạn tự làm nhé.' };
  const held = reduceRun({ ...IDLE, status: 'running' }, { type: 'status', status: 'paused_user', message: 'x', guard }, 1);
  assert.deepEqual([held.guard, runBadge(held)], [guard, [guard.title, 'ask']]);
  assert.equal(reduceRun(held, { type: 'timer_tick', remaining_sec: 9 }, 2).guard, guard);
  assert.equal(reduceRun(held, { type: 'status', status: 'running', message: 'y' }, 3).guard, null);
  assert.equal(syncRuns({}, [{ session_id: 'a', status: 'paused_user', guard }]).a.guard, guard);
});
