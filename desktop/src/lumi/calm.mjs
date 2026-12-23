/** Thở 4-7-8 và bài tập theo hiệp: chỉ tính xem ở mốc này đang làm gì, không đụng tới màn hình. Android và iPhone dùng cùng công thức. */

const BREATHS = [['Hít vào', 4], ['Giữ hơi', 7], ['Thở ra', 8]];
export const BREATH_ROUNDS = 3; // 3 vòng 19 giây, vừa tròn một phút
export const READY_SEC = 5; // vài giây để vào tư thế trước hiệp đầu

const ease = (u) => u * u * (3 - 2 * u);

/** @returns {{label, left, round, size}} `size` từ 0 (thở hết) đến 1 (hít đầy); null khi đã xong. */
export function breathAt(sec) {
  const cycle = BREATHS.reduce((sum, [, s]) => sum + s, 0);
  const round = Math.floor(sec / cycle);
  if (round >= BREATH_ROUNDS) return null;
  let at = sec - round * cycle;
  const step = BREATHS.findIndex(([, s]) => { if (at < s) return true; at -= s; return false; });
  const [label, length] = BREATHS[step];
  const u = ease(at / length);
  return { label, left: Math.ceil(length - at), round: round + 1, size: step === 0 ? u : step === 1 ? 1 : 1 - u };
}

/** Hiệp cuối không có quãng nghỉ theo sau. */
export function workoutAt(sec, { work, rest, rounds }) {
  if (sec < READY_SEC) return { label: 'Chuẩn bị', kind: 'ready', left: Math.ceil(READY_SEC - sec), round: 1, part: sec / READY_SEC };
  const at = sec - READY_SEC;
  const round = Math.floor(at / (work + rest));
  if (at >= rounds * (work + rest) - rest) return null;
  const inside = at - round * (work + rest);
  return inside < work
    ? { label: 'Tập', kind: 'work', left: Math.ceil(work - inside), round: round + 1, part: inside / work }
    : { label: 'Nghỉ', kind: 'rest', left: Math.ceil(work + rest - inside), round: round + 1, part: (inside - work) / rest };
}

/** Bài giãn cơ: hết động tác này sang động tác kế, không nghỉ giữa. `part` là phần đã qua của động tác. */
export function stretchAt(at, { moves, sec }) {
  const step = Math.floor(at / sec);
  if (step >= moves.length) return null;
  const inside = at - step * sec;
  return { label: moves[step], kind: 'work', left: Math.ceil(sec - inside), round: step + 1, part: inside / sec };
}

/** Chuông pha lê: ba nốt ngân dài, cùng dạng công thức với sounds.json. */
export const CHIME = [
  ['tone', 1046.5, 0, 3.4, 0.16], ['tone', 1568, 0.05, 2.8, 0.09], ['tone', 2093, 0.1, 2.2, 0.05], ['tone', 2637, 0.16, 1.6, 0.03],
];

export const NOISES = { rain: 'Tiếng mưa', white: 'Tiếng ồn trắng' };
