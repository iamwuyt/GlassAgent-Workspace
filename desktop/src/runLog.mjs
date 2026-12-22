/** Nhật ký Agent: phần tính toán, không đụng tới màn hình. Dạng dữ liệu xem backend/run_log.py. */

export const TIERS = [
  ['green', 'Tầng Xanh'], // tự chạy
  ['orange', 'Tầng Cam'], // đã hỏi người dùng
  ['red', 'Tầng Đỏ'], // bị khóa
  ['smart_stop', 'Smart Stop'], // tự dừng lại chờ
];
const TIER_LABEL = Object.fromEntries(TIERS);
const STATUS_LABEL = { error: 'Lỗi', denied: 'Bị từ chối', blocked: 'Đã chặn' };
const END_LABEL = { done: 'Lượt chạy đã xong', stopped: 'Lượt chạy bị dừng', failed: 'Lượt chạy chưa làm xong việc' };

export const stepLabel = (e) => [TIER_LABEL[e.tier] || e.tier, STATUS_LABEL[e.status]].filter(Boolean).join(' · ');
export const endLabel = (e) => END_LABEL[e.status] || END_LABEL.done;

const two = (n) => String(n).padStart(2, '0');
export const clock = (ts) => { const d = new Date(ts); return `${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}`; };
export const duration = (ms) => { const s = Math.max(0, Math.round(ms / 1000)); return `${two(Math.floor(s / 60))}m ${two(s % 60)}s`; };
export const took = (ms) => (ms >= 10000 ? `${(ms / 1000).toFixed(1)} giây` : `${ms || 0} ms`);

/** Số bước, số bước mỗi tầng, số lỗi và tổng thời gian; lượt đang chạy tính tới lúc này. */
export function summarize(entries, now, live) {
  const out = { steps: 0, tiers: {}, errors: 0, ms: 0 };
  let start = null;
  let last = 0;
  const close = (ts) => { if (start !== null) out.ms += Math.max(0, ts - start); start = null; };
  for (const e of entries) {
    if (e.kind === 'run') { close(last); start = e.ts; }
    if (e.kind === 'step') {
      out.steps += 1;
      out.tiers[e.tier] = (out.tiers[e.tier] || 0) + 1;
      if (e.status === 'error') out.errors += 1;
    }
    if (e.kind === 'end') close(e.ts);
    last = e.ts;
  }
  close(live ? now : last);
  return out;
}

/** Lọc theo tầng; vẫn giữ dòng mở đầu của những lượt chạy còn bước để biết bước thuộc việc nào. */
export function filterLog(entries, tier) {
  if (tier === 'all') return entries;
  const out = [];
  let head = null;
  for (const e of entries) {
    if (e.kind === 'run') head = e;
    if (e.kind !== 'step' || e.tier !== tier) continue;
    if (head) out.push(head);
    head = null;
    out.push(e);
  }
  return out;
}

const DETAIL_LABEL = {
  url: 'Trang', path: 'Đường dẫn', src: 'Từ', dst: 'Đến', target: 'Ứng dụng', key: 'Phím', command: 'Lệnh',
  element_id: 'Phần tử', server: 'MCP', tool: 'Công cụ', seconds: 'Số giây chờ',
};
const xy = (x, y) => `(${Number(x).toFixed(3)}, ${Number(y).toFixed(3)})`;

/** Các dòng [tên, giá trị] khi mở chi tiết một bước. */
export function stepRows(e) {
  const d = e.detail || {};
  const rows = [];
  if (d.x !== undefined && d.y !== undefined) rows.push(['Tọa độ', xy(d.x, d.y) + (d.to_x !== undefined ? ` tới ${xy(d.to_x, d.to_y)}` : '')]);
  for (const [k, name] of Object.entries(DETAIL_LABEL)) if (d[k] !== undefined) rows.push([name, String(d[k])]);
  if (e.thought) rows.push(['Lý do', e.thought]);
  if (e.result) rows.push(['Kết quả', e.result]);
  rows.push(['Thời gian', took(e.ms)]);
  return rows;
}

/** Bản tóm tắt để dán vào tin nhắn. */
export function summaryText(title, entries, now, live) {
  const s = summarize(entries, now, live);
  const steps = entries.filter((e) => e.kind === 'step');
  const lines = [
    `Nhật ký Agent: ${title}`,
    `${s.steps} bước, tổng thời gian ${duration(s.ms)}, ${s.errors} lỗi`,
    TIERS.filter(([id]) => s.tiers[id]).map(([id, name]) => `${name}: ${s.tiers[id]}`).join(', '),
  ];
  const bad = steps.filter((e) => e.status !== 'ok').slice(-10);
  if (bad.length) lines.push('', 'Những bước cần xem:', ...bad.map((e) => `#${e.n} ${clock(e.ts)} ${stepLabel(e)}: ${e.title}${e.status === 'error' && e.result ? ` (${e.result})` : ''}`));
  const end = steps[steps.length - 1];
  if (end) lines.push('', `Bước cuối: #${end.n} ${end.title}`);
  return lines.join('\n');
}
