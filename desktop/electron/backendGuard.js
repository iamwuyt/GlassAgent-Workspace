/** Khi phần nền Python tự tắt: bật lại, nhưng không lặp mãi nếu nó cứ tắt ngay sau khi mở. */
const DELAYS_MS = [800, 3000, 8000];
const WINDOW_MS = 10 * 60 * 1000;

/** Số mili giây phải chờ rồi bật lại, hoặc null nếu đã thử đủ trong 10 phút vừa qua. `history` là giờ của các lần bật lại. */
function nextDelay(history, now) {
  const recent = history.filter((t) => now - t < WINDOW_MS).length;
  return recent < DELAYS_MS.length ? DELAYS_MS[recent] : null;
}

module.exports = { nextDelay, WINDOW_MS };
