// 30 nét mặt của Lumi, 4 chuỗi câu chuyện và các chuyển động khi đổi nét. Không dùng DOM nên kiểm thử được bằng node.
// Android (LumiFaces.kt) và iPhone (LumiFaces.swift) dùng cùng công thức; faces.json là số liệu đối chiếu cho cả ba.
const TAU = Math.PI * 2;
const { sin, cos, abs, max, min, PI } = Math;

export const FACE_NAMES = [
  'Liếc trái', 'Liếc phải', 'Ngước suy tư', 'Cười cong', 'Nháy trái', 'Nháy phải', 'Lấp lánh', 'Tập trung', 'Tròn xoe', 'Ngái ngủ',
  'Cười tít', 'Nghiêng đầu', 'Nhìn quanh', 'Chớp đôi', 'Má ửng ngại', 'Ngầu', 'Nhịp tim ấm', 'Ba chấm', 'Thư thái', 'Hào hứng',
  'Ngủ sâu', 'Giật mình', 'Ngáp dài', 'Thở phào', 'Bối rối nhẹ', 'Gật gù', 'Nheo dò xét', 'Nhảy nhót', 'Lắng nghe', 'Trân trọng',
];

/** Mỗi chuỗi là một câu chuyện nhỏ, nét này dẫn sang nét kia. Chuỗi đầu có cảnh ngủ nên không dùng khi đang làm việc. */
export const CHAINS = [
  [9, 22, 20, 21, 8, 12, 23, 3],
  [0, 1, 11, 2, 26, 7, 6, 19],
  [13, 4, 5, 10, 14, 15, 27],
  [28, 24, 17, 25, 16, 29, 18],
];

const LIVELY = [6, 19, 21, 27];
/** Xong việc và cảnh báo thì nảy mạnh như lúc được chạm. */
const LOUD = ['done', 'ask', 'red_lock'];
const SLOW = [9, 18, 20, 22];
const FAST = [19, 21, 27];

const pill = (x, y, w, h) => ({ k: 'pill', n: [x, y, w, h], c: 'ink', a: 1 });
const dot = (x, y, r, c = 'ink', a = 1) => ({ k: 'dot', n: [x, y, r], c, a });
const arc = (x, y, r, from, to, w, c = 'ink', a = 1) => ({ k: 'arc', n: [x, y, r, from, to, w], c, a });
const line = (w, ...points) => ({ k: 'line', n: [w, ...points], c: 'ink', a: 1 });
const text = (s, x, y, size, c, a) => ({ k: 'text', s, n: [x, y, size], c, a });
const up = (x, y, r, w) => arc(x, y, r, 1.15 * PI, 1.85 * PI, w);
const down = (x, y, r, w) => arc(x, y, r, 0.15 * PI, 0.85 * PI, w);
const pair = (y, h, w = 13, dx = 0) => [pill(-24 + dx, y, w, h), pill(11 + dx, y, w, h)];

function star(x, y, r, t) {
  const n = [];
  for (let i = 0; i < 8; i += 1) {
    const a = (i * PI) / 4 + t * 1.2;
    const rr = i % 2 ? r * 0.34 : r;
    n.push(x + cos(a) * rr, y + sin(a) * rr);
  }
  return { k: 'poly', n, c: 'ink', a: 1 };
}

/**
 * Hình của một nét mặt, tính theo khung 260 đơn vị, gốc ở giữa vòng.
 * @param open 1 là mắt mở, nhỏ hơn khi tự chớp. @param sym độ rõ 0..1 của ký hiệu phụ (z, !, ?, má hồng), vừa hiện vừa trôi lên.
 */
export function faceItems(i, t, open = 1, sym = 1) {
  const lift = (1 - sym) * 8;
  switch (i) {
    case 0:
    case 1: return pair(-12 * open, 24 * open);
    case 2: return pair(-12, 19);
    case 3: return [up(-17, 4, 9, 4.6), up(17, 4, 9, 4.6)];
    case 4: return [up(-17, 3, 9, 4.6), pill(11, -11, 13, 22)];
    case 5: return [pill(-24, -11, 13, 22), up(17, 3, 9, 4.6)];
    case 6: return [star(-18, 0, 12, t), star(18, 0, 12, t)];
    case 7: return [pill(-26, -6, 16, 12), pill(10, -6, 16, 12)];
    case 8: { const r = 9.5 + sin(t * 4) * 1.2; return [dot(-18, 0, r), dot(18, 0, r)]; }
    case 9: { const y = 2 + sin(t * 1.4) * 2; return [pill(-24, y, 14, 8), pill(10, y, 14, 8)]; }
    case 10: return [line(4.6, -26, -7, -11, 0, -26, 7), line(4.6, 26, -7, 11, 0, 26, 7)];
    case 11: return [pill(-25, -13, 14, 26), pill(12, -6, 11, 13)];
    case 12: return pair(-12 * open, 24 * open, 13, sin(t * 2.8) * 10);
    case 13: { const b = sin(t * 5.2) > 0.7 ? 0.18 : 1; return pair(-12 * b, 24 * b); }
    case 14: return [up(-17, 3, 8.5, 4.4), up(17, 3, 8.5, 4.4), dot(-32, 9 + lift / 2, 4.5, 'orange', 0.68 * sym), dot(32, 9 + lift / 2, 4.5, 'orange', 0.68 * sym)];
    case 15: return [pill(-27, -3.5, 19, 7), pill(8, -3.5, 19, 7)];
    case 16: { const p = 1 + sin(t * 4.5) * 0.14; return [pill(-24 * p, -11 * p, 13 * p, 22 * p), pill(11 * p, -11 * p, 13 * p, 22 * p)]; }
    case 17: return [-1, 0, 1].map((k) => dot(k * 16, sin(t * 4.5 + k * 1.1) * 5, 4.8));
    case 18: return [down(-17, -1, 8.5, 4.4), down(17, -1, 8.5, 4.4)];
    case 19: return pair(-11 - abs(sin(t * 4.2)) * 7, 22);
    case 20: {
      const z = sin(t * 2.2) * 3;
      return [down(-17, 2, 8.5, 4.2), down(17, 2, 8.5, 4.2), text('z', 24, -16 + z + lift, 14, 'sky', sym), text('z', 34, -26 - z + lift, 10, 'sky', sym)];
    }
    case 21: { const y = -abs(sin(t * 14)) * 5; return [pill(-25, -16 + y, 15, 30), pill(10, -16 + y, 15, 30), text('!', 30, -14 + y + lift, 20, 'orange', sym)]; }
    case 22: return [pill(-24, 0, 14, 7), pill(10, 0, 14, 7), arc(0, 18, 5 + abs(sin(t * 1.8)) * 4.5, 0, TAU, 3)];
    case 23: return [up(-17, 2, 8, 4.2), up(17, 2, 8, 4.2), dot(34, -14, 3.5, 'sky', 0.6)];
    case 24: return [pill(-24, -11, 14, 22), pill(11, -11, 14, 22), text('?', 30, -14 + lift, 14, 'orange', sym)];
    case 25: return pair(-10 + sin(t * 4.5) * 4.5, 20);
    case 26: { const x = sin(t * 3.2) * 3; return [pill(-26 + x, -5, 17, 10), pill(9 + x, -5, 17, 10)]; }
    case 27: { const y = sin(t * 7.5) * 5; return [pill(-25, -12 + y, 14, 24), pill(11, -12 - y, 14, 24)]; }
    case 28: { const r = 34 + lift * 0.4; return [pill(-23, -9, 12, 18), pill(11, -9, 12, 18), arc(0, 0, r, -0.35, 0.35, 3, 'sky', sym), arc(0, 0, r, PI - 0.35, PI + 0.35, 3, 'sky', sym)]; }
    default: { const r = 10 + sin(t * 3.5) * 1.4; return [dot(-18, 0, r * 0.72, 'orange'), dot(18, 0, r * 0.72, 'orange'), dot(-18, -2, r * 0.25), dot(18, -2, r * 0.25)]; }
  }
}

/** Góc lắc của cả đôi mắt, cộng thêm vào độ nghiêng của chuyển động. */
export const faceSway = (i, t) => (i === 24 ? sin(t * 2.5) * 0.14 : 0);

const CLOSE = 95;
const OPEN = 155;
const FRAME = 1000 / 60;
export const SLEEP_AFTER = 5 * 60 * 1000;

/** Độ mở của mắt [ngang, dọc] sau khi bắt đầu đổi nét được `ms`: khép nhanh dần, mở ra hơi quá đà rồi về chỗ. */
export function lidAt(ms) {
  if (ms < 0 || ms >= CLOSE + OPEN) return [1, 1];
  if (ms < CLOSE) {
    const u = (ms / CLOSE) ** 2;
    return [1 + 0.14 * u, 1 - 0.92 * u];
  }
  const u = (ms - CLOSE) / OPEN - 1;
  const back = 1 + 2.70158 * u ** 3 + 1.70158 * u ** 2;
  return [1.14 - 0.14 * back, 0.08 + 0.92 * back];
}

/** Tốc độ lượn sóng của vòng theo trạng thái. */
export function speedOf(mood, face, hour) {
  if (mood === 'agent_timer' || mood === 'resume') return 1.45;
  if (mood === 'voice') return 2;
  if (mood === 'pause') return 0.14;
  if (mood === 'sleep') return 0.35;
  if (mood === 'curious' || mood === 'think') return 1.02;
  const base = hour >= 22 || hour < 5 ? 0.42 : 0.65;
  if (mood !== 'idle') return base;
  return base * (SLOW.includes(face) ? 0.6 : FAST.includes(face) ? 1.6 : 1);
}

/**
 * Quyết định Lumi đang mang nét nào và chuyển động ra sao. Lúc rảnh (`idle`) và lúc Agent chạy (`agent_timer`),
 * Lumi đi theo các chuỗi 30 nét, mỗi nét 3 đến 6 giây. Mọi mốc thời gian tính bằng mili giây.
 */
export class LumiMotion {
  constructor(now, random = Math.random) {
    this.random = random;
    this.chain = 1;
    this.stepIdx = 0;
    this.mood = 'idle';
    this.face = CHAINS[1][0];
    this.pending = null;
    this.changedAt = -Infinity;
    this.shownAt = now;
    this.nextFace = now + this.#hold();
    this.lastActive = now;
    this.last = now;
    this.squash = 0;
    this.squashSpeed = 0;
    this.lookX = 0;
    this.lookY = 0;
    this.tilt = 0;
    this.flow = 0;
    this.speed = 0.65;
  }

  #hold() { return 3000 + this.random() * 3000; }

  wake(now) { this.lastActive = now; }

  /** Nảy lên một cái, ví dụ khi được chạm vào. */
  kick(power = 0.085) { this.squashSpeed = power; }

  /** Đổi nét ngay: `rest` về nét thư thái, còn lại là một nét bất kỳ khác nét đang mang. */
  jump(now, rest = false) {
    this.lastActive = now;
    const spots = CHAINS.flatMap((chain, i) => chain.map((face, j) => [i, j, face])).filter(([i, , face]) => (rest ? face === 18 : i > 0 && face !== this.face));
    [this.chain, this.stepIdx] = spots[min(spots.length - 1, Math.floor(this.random() * spots.length))];
    this.nextFace = now + this.#hold();
  }

  #advance(working) {
    this.stepIdx += 1;
    if (this.stepIdx < CHAINS[this.chain].length && !(working && this.chain === 0)) return;
    const from = working ? 1 : 0;
    const choices = CHAINS.map((_, i) => i).filter((i) => i >= from && i !== this.chain);
    this.chain = choices[min(choices.length - 1, Math.floor(this.random() * choices.length))];
    this.stepIdx = 0;
  }

  /** `forced` là nét do app yêu cầu; null thì Lumi tự đổi. `near`: con trỏ hoặc ngón tay đang ở gần. */
  step(now, forced = null, near = false, hour = 12) {
    if (forced || near) this.lastActive = now;
    const working = forced === 'agent_timer';
    let mood = forced || (near ? 'curious' : now - this.lastActive > SLEEP_AFTER ? 'sleep' : 'idle');
    if (mood === 'happy') mood = 'idle';
    const story = mood === 'idle' || working;
    if (story && (now >= this.nextFace || (working && this.chain === 0))) {
      this.#advance(working);
      this.nextFace = now + this.#hold();
    }
    const face = story ? CHAINS[this.chain][this.stepIdx] : -1;
    if (!this.pending && (mood !== this.mood || face !== this.face)) {
      this.pending = { mood, face };
      this.changedAt = now;
      this.kick(LIVELY.includes(face) || LOUD.includes(mood) ? 0.085 : 0.032);
    }
    const age = now - this.changedAt;
    if (this.pending && age >= CLOSE) {
      this.mood = this.pending.mood;
      this.face = this.pending.face;
      this.pending = null;
      this.shownAt = now;
    }
    [this.lidX, this.lidY] = lidAt(age);
    this.lidY = max(0.06, this.lidY);
    this.symbol = max(0, min(1, (now - this.shownAt - 35) / 240));
    this.age = now - this.shownAt;
    this.#move(now, hour);
  }

  // Lò xo và các độ lệch tính theo từng nhịp 1/60 giây, nên màn hình 60 hay 120 Hz đều chuyển động như nhau.
  #move(now, hour) {
    const f = this.face;
    const x = f === 0 ? -7 : f === 1 ? 7 : 0;
    const y = f === 2 ? -7 : f === 9 || f === 20 ? 3 : 0;
    const tilt = f === 11 ? -0.09 : f === 24 ? 0.11 : 0;
    const speed = speedOf(this.mood, f, hour);
    if (now - this.last > 500) this.last = now - FRAME;
    while (now - this.last >= FRAME - 0.01) {
      this.last += FRAME;
      this.squashSpeed = (this.squashSpeed - this.squash * 0.22) * 0.76;
      this.squash += this.squashSpeed;
      this.lookX += (x - this.lookX) * 0.16;
      this.lookY += (y - this.lookY) * 0.16;
      this.tilt += (tilt - this.tilt) * 0.14;
      this.speed += (speed - this.speed) * 0.06;
      this.flow += (this.speed * FRAME) / 1000;
    }
  }
}
