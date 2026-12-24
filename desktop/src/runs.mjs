/** Trạng thái chạy của từng phiên. Hàm thuần, không đụng tới màn hình hay âm thanh. */

export const IDLE = Object.freeze({
  status: 'idle',
  mode: 'agent',
  text: '',
  steps: [],
  phase: '',
  phaseTs: 0,
  scan: '', // Agent đang nhìn vào đâu: 'tree' = cây phần tử của trang, 'vision' = ảnh chụp màn hình
  startTs: 0,
  remaining: 300,
  approval: null,
  guard: null, // Tầng Đỏ hoặc Smart Stop đang giữ việc lại: { kind, title, body }
  quota: null, // lý do chờ quota khi backend không gửi kèm thẻ lỗi
  problem: null, // thẻ báo lỗi của Lumi: { ...problem, paused, text }; paused = việc đang chờ, chưa hỏng
  broken: false, // lượt vừa rồi bị dừng hoặc gặp lỗi
  unseen: false, // xong trong lúc người dùng ở phiên khác
});

const LIVE = new Set(['running', 'waiting_approval', 'paused_quota', 'paused_user']);
export const isLive = (run) => LIVE.has(run?.status);

/** Phiên đang điều khiển máy tính, mỗi lúc chỉ có một. */
export const desktopRunId = (runs) => Object.keys(runs).find((id) => isLive(runs[id]) && runs[id].mode === 'agent') || null;

const two = (n) => String(n).padStart(2, '0');

/** Đồng hồ phút và giây; null là việc chạy không giới hạn thời gian. */
export function clockText(sec) {
  if (sec === null) return '∞';
  const s = Math.max(0, Number(sec) || 0);
  return `${two(Math.floor(s / 60))}:${two(s % 60)}`;
}

function addStep(run, evt, now) {
  const desc = String(evt.message || '').trim();
  const { steps } = run;
  if (!desc || steps[steps.length - 1]?.desc === desc) return steps;
  const sec = run.startTs ? Math.max(0, Math.floor((now - run.startTs) / 1000)) : 0;
  const n = (steps[steps.length - 1]?.n || 0) + 1;
  return [
    ...steps.map((s) => ({ ...s, done: true })).slice(-5),
    { id: `step-${now}-${n}`, n, title: `Bước ${n} · ${evt.phase || 'Đang xử lý'}`, stamp: `${two(Math.floor(sec / 60))}.${two(sec % 60)}`, desc: desc.slice(0, 120), done: false },
  ];
}

const quotaOf = (problem) => ({ provider: problem.provider, message: `${problem.title}. ${problem.body}`, kind: problem.kind });

export function finished(run, text) {
  return {
    ...run,
    status: 'idle', phase: '', phaseTs: 0, scan: '', approval: null, guard: null, quota: null,
    problem: run.problem?.paused ? null : run.problem,
    text: text ?? run.text,
    steps: run.steps.map((s) => ({ ...s, done: true })),
  };
}

export function reduceRun(run, evt, now) {
  switch (evt.type) {
    case 'run_started':
      return {
        ...IDLE, status: 'running', mode: evt.chat_mode || 'agent', startTs: now, phaseTs: now,
        remaining: evt.time_limit_sec === 0 ? null : evt.time_limit_sec || 300, text: 'Agent đang bắt đầu...',
        steps: [{ id: `step-${now}`, n: 1, title: 'Bước 1 · Khởi tạo tác vụ', stamp: '00.00', desc: 'Đang phân tích yêu cầu và chuẩn bị công cụ thực thi.', done: false }],
      };
    case 'timer_tick':
      return { ...run, remaining: evt.remaining_sec };
    case 'status': {
      const next = { ...run, status: evt.status || run.status, scan: evt.scan || '' };
      if (evt.status) next.guard = evt.guard || null;
      if (evt.message) Object.assign(next, { text: evt.message, steps: addStep(run, evt, now) });
      if (evt.phase) Object.assign(next, { phase: evt.phase, phaseTs: now });
      else if (evt.status === 'idle' || evt.status === 'stopping') Object.assign(next, { phase: '', phaseTs: 0 });
      if (evt.retrying) Object.assign(next, { quota: null, problem: run.problem?.paused ? { ...run.problem, retrying: true } : run.problem });
      return next;
    }
    case 'agent_message':
      return { ...run, text: `${evt.agentName || 'Agent'}: ${(evt.content || '').slice(0, 64)}` };
    case 'message_stream_end':
      return { ...run, text: `${evt.message?.agentName || 'Lumi'}: ${(evt.message?.content || '').slice(0, 64)}` };
    case 'approval_required':
      return { ...run, status: 'waiting_approval', mode: evt.action?.type === 'local' ? 'local' : run.mode, approval: { step: evt.step, action: evt.action, description: evt.description, can_always: evt.can_always, others: evt.others }, text: evt.others ? evt.description : `Xin duyệt: ${evt.description}` };
    case 'quota_paused': {
      const name = String(evt.provider || '').toUpperCase();
      return {
        ...run, status: 'paused_quota',
        quota: { provider: evt.provider, message: evt.message, kind: evt.problem?.kind || 'quota' },
        problem: evt.problem ? { ...evt.problem, paused: true, later: run.problem?.later } : run.problem,
        text: evt.problem?.title || `Tạm dừng do hết quota ${name}`,
      };
    }
    case 'ai_recovered':
      return { ...run, problem: null };
    case 'error':
      return { ...finished(run), broken: true, problem: evt.problem ? { ...evt.problem, paused: false, text: evt.message } : null, text: evt.message || 'Đã xảy ra lỗi.' };
    case 'run_finished':
      return finished(run, evt.message || (run.broken ? run.text : 'Đã hoàn tất.'));
    default:
      return run;
  }
}

/** Nối lại với backend: phiên nào backend không còn chạy thì coi như xong, phiên đang chạy thì lấy lại trạng thái. */
export function syncRuns(runs, live = []) {
  const next = {};
  for (const [id, run] of Object.entries(runs)) next[id] = isLive(run) ? finished(run) : run;
  for (const st of live) {
    const status = st.status === 'awaiting_approval' ? 'waiting_approval' : st.status;
    next[st.session_id] = {
      ...(runs[st.session_id] || IDLE),
      status, mode: st.chat_mode || 'agent', remaining: st.remaining_sec, approval: st.approval || null, guard: st.guard || null,
      problem: st.problem ? { ...st.problem, paused: true } : null, quota: st.problem ? quotaOf(st.problem) : null,
    };
  }
  return next;
}

/** Một dòng trạng thái cho danh sách phiên: [chữ, kiểu] hoặc null khi không có gì đáng nói. */
export function runBadge(run) {
  if (!run) return null;
  if (run.status === 'waiting_approval') return [`Chờ duyệt${run.approval?.step ? ` · Bước ${run.approval.step}` : ''}`, 'ask'];
  if (run.status === 'paused_quota') return [run.problem?.title || 'Chờ nguồn AI', 'ask'];
  if (run.status === 'paused_user') return run.guard ? [run.guard.title, 'ask'] : ['Đang tạm dừng', 'pause'];
  if (run.status === 'running') return [run.mode === 'agent' ? run.text || 'Đang chạy' : 'Đang trả lời', 'live'];
  if (run.problem) return [run.problem.title, 'bad'];
  return run.unseen ? ['Đã xong, chưa xem', 'done'] : null;
}

/** Chế độ của một phiên; phiên cũ chưa lưu chế độ thì đoán từ tin nhắn. */
export function sessionMode(session) {
  if (session.mode) return session.mode;
  const msgs = session.messages || [];
  if (msgs.some((m) => m.generated_image)) return 'image_gen';
  if (msgs.some((m) => m.artifact)) return msgs.some((m) => m.artifact?.type === 'web') ? 'web_builder' : 'code_studio';
  // Trò chuyện chỉ có một mình Lumi; chế độ Agent có tin của Điều phối và các trợ lý khác.
  return msgs.some((m) => m.role !== 'user' && m.agent && m.agentName !== 'Lumi') ? 'agent' : 'chat';
}
