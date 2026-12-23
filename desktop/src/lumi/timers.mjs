/** Hẹn giờ, báo thức và gợi ý chạy tại máy: phần tính toán, không đụng tới màn hình. Dạng dữ liệu xem backend/local_actions/timers.py. */

export const NO_TIMERS = Object.freeze({ items: [], stopwatch: null, ringing: [] });
const COUNTDOWN = new Set(['timer', 'focus', 'rest']);

const two = (n) => String(n).padStart(2, '0');

/** 65000 thành "01:05", từ một giờ trở lên thành "1:00:05". */
export function lengthText(ms) {
  const s = Math.max(0, Math.round(ms / 1000));
  const h = Math.floor(s / 3600);
  return `${h ? `${h}:` : ''}${two(Math.floor((s % 3600) / 60))}:${two(s % 60)}`;
}

function clockAt(at, now) {
  const d = new Date(at);
  const today = new Date(now).toDateString() === d.toDateString();
  return `${two(d.getHours())}:${two(d.getMinutes())}${today ? '' : ` ngày ${d.getDate()}/${d.getMonth() + 1}`}`;
}

/** Các dòng hiện trên ô nhập: chuông đang kêu trước, rồi đồng hồ bấm giờ, rồi mục gần tới giờ nhất. */
export function timerRows(timers, now, limit = 3) {
  const ringing = timers.ringing.map((r) => ({ id: r.id, ringing: true, label: r.label, value: r.kind === 'reminder' ? 'Tới giờ rồi' : 'Hết giờ' }));
  if (ringing.length) ringing.forEach((r, i) => { if (timers.ringing[i].kind === 'alarm') r.value = clockAt(timers.ringing[i].at, now); });
  const watch = timers.stopwatch ? [{ id: 'stopwatch', label: 'Bấm giờ', value: lengthText(now - timers.stopwatch) }] : [];
  const items = timers.items.map((i) => ({
    id: i.id, label: i.label, repeat: Boolean(i.every || i.month),
    value: COUNTDOWN.has(i.kind) ? lengthText(i.at - now) : clockAt(i.at, now),
  }));
  return [...ringing, ...[...watch, ...items].slice(0, limit)];
}

/** Đồng hồ cho Mini-Bar khi không có việc nào chạy: đếm ngược gần nhất, không có thì đồng hồ bấm giờ. */
export function miniClock(timers, now) {
  const next = timers.items.find((i) => COUNTDOWN.has(i.kind));
  if (next) return { title: next.label, time: lengthText(next.at - now) };
  return timers.stopwatch ? { title: 'Bấm giờ', time: lengthText(now - timers.stopwatch) } : null;
}

/** Tiếng và lời báo khi một mục tới giờ. Lỡ giờ lúc máy tắt thì chỉ báo chữ. */
export function ringNote(item, now) {
  if (item.late) return { title: 'Bạn đã lỡ một lời nhắc', body: `${item.label}, lúc ${clockAt(item.at, now)}` };
  if (item.then) return { title: 'Lumi vừa làm việc đã hẹn', body: item.label };
  return item.kind === 'reminder' ? { title: 'Lumi nhắc bạn', body: item.label } : { title: item.label, body: item.kind === 'alarm' ? clockAt(item.at, now) : 'Hết giờ rồi' };
}

/** Bốn gợi ý: cho đoạn vừa copy trước, rồi theo buổi, cuối cùng tùy đang nối điện thoại hay không. Khuya dùng chung gợi ý buổi tối. */
export function chipsFor(chips, slot, linked, copied) {
  if (!chips) return [];
  const usual = [...(chips[slot] || chips.evening), linked ? chips.linked : chips.alone];
  return [...(copied || []), ...usual].slice(0, 4).map(([label, say]) => ({ label, say }));
}
