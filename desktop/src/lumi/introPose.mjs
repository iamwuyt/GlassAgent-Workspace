/**
 * Chuyển động của Lumi trong 5 đoạn mở đầu, lấy nguyên từ maket. `e` là số giây đã chạy.
 * Bản Android (IntroPose.kt) và iPhone (IntroPose.swift) dùng cùng công thức; sửa một nơi thì sửa cả ba.
 */
const REST = { scaleX: 1, scaleY: 1, y: 0, tilt: 0, gaze: 0, eyes: 1, arc: 1, wobble: 4.8, speed: 0.95, pulse: 0, sparkles: false, follow: false };

const clamp = (x) => Math.max(0, Math.min(1, x));
const ease = (x) => 1 - (1 - clamp(x)) ** 3;
const even = (scale, rest) => ({ scaleX: scale, scaleY: scale, ...rest });
/** Co giãn giữ nguyên diện tích: cao lên thì hẹp lại. */
const squash = (k, rest) => ({ scaleX: 1 / k, scaleY: k, ...rest });

const POSES = {
  minimal(e) {
    if (e < 1.8) return even(0.38 + 0.62 * ease(e / 1.8), { eyes: ease(e / 1.8) * 0.85, wobble: 2.2, speed: 0.55 });
    if (e < 3.8) return { wobble: 3.8, speed: 0.8 };
    if (e < 5.3) return even(1.02, { gaze: Math.sin(((e - 3.8) / 1.5) * Math.PI * 2) * 0.45, wobble: 4.2, speed: 0.85 });
    return { wobble: 3.6, speed: 0.78 };
  },
  dynamic(e) {
    const pulse = (from, len) => (e - from < len ? ease((e - from) / len) : 0);
    if (e < 1.7) return even(0.56 + 0.44 * ease(e / 1.35), { eyes: ease(e / 1.35), speed: 1.45, wobble: 4.4, pulse: pulse(0, 1.25) });
    if (e < 3.7) return even(1 + Math.sin(((e - 1.7) / 2) * Math.PI) * 0.03, { speed: 1.5, wobble: 4.2, pulse: pulse(1.7, 1.35) });
    if (e < 5.5) return even(1 + Math.sin(((e - 3.7) / 1.8) * Math.PI) * 0.025, { speed: 1.35, wobble: 4, pulse: pulse(3.7, 1.25) });
    return { speed: 1, wobble: 3.6 };
  },
  cute(e) {
    if (e < 1.8) {
      const p = clamp(e / 1.35);
      const wave = Math.sin(p * Math.PI * 2);
      return squash(1 + wave * 0.075 * (1 - p), {
        y: (1 - ease(p)) * 44 - Math.exp(-4.8 * p) * wave * 10, eyes: ease(e / 0.45), speed: 1.15, wobble: 4.6,
      });
    }
    if (e < 3.9) {
      const look = Math.sin(((e - 1.8) / 2.1) * Math.PI * 2);
      return { y: -look * 2.5, gaze: look * 0.82, tilt: look * 0.11, speed: 1, wobble: 4.5 };
    }
    if (e < 6) {
      const hop = ((1 - Math.cos(((e - 3.9) / 2.1) * Math.PI * 4)) * 0.5) ** 0.82;
      return squash(1 + (hop - 0.35) * 0.055, { y: -hop * 14, sparkles: true, speed: 1.1, wobble: 4.6 });
    }
    const u = e - 6;
    return { y: -Math.sin(u * 2.2) * 2.5, tilt: Math.sin(u * 1.4) * 0.035, sparkles: true, speed: 0.92, wobble: 4.2 };
  },
  cinematic(e) {
    if (e < 2.3) return even(0.85 + 0.15 * ease(e / 2.2), { arc: ease(e / 2.2), eyes: 0, wobble: 2, speed: 0.65 });
    if (e < 4.7) return { eyes: ease((e - 2.3) / 1.4), wobble: 4.4, speed: 0.9, sparkles: true };
    if (e < 6.8) return even(1.03, { wobble: 4.8, speed: 1.3, sparkles: true });
    return { wobble: 3.8, speed: 0.85 };
  },
  interactive(e) {
    if (e < 1.8) return even(0.72 + 0.28 * ease(e / 1.8), { eyes: ease(e / 1.8), wobble: 3, speed: 0.6 });
    if (e < 3.9) return { follow: true, wobble: 4.5, speed: 0.9 };
    return { follow: true, wobble: 4.8, speed: 1 };
  },
};

export const introPose = (id, e) => ({ ...REST, ...POSES[id](e) });

/** Đoạn thoại đang hiện ở giây `e`. */
export const beatAt = (beats, e) => beats.reduce((now, b, i) => (e >= b.at ? i : now), 0);

/** Chọn ngẫu nhiên một đoạn, không lặp lại đoạn vừa xem lần trước. */
export function pickIntro(intros, last, random = Math.random) {
  const pool = intros.filter((i) => i.id !== last);
  return pool[Math.floor(random() * pool.length)];
}
