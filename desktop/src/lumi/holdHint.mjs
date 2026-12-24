const KEY = 'glass.holdHint';
const OPENS = 3;
let seen = null;

/** Lời nhắc giữ nút để nói: hiện ở ba lần mở app đầu tiên, hoặc tới khi đã nói thử một lần. */
export function showHoldHint(store = globalThis.localStorage) {
  if (seen !== null) return seen;
  let opens = 0;
  try {
    opens = Number(store.getItem(KEY)) || 0;
    if (opens < OPENS) store.setItem(KEY, String(opens + 1));
  } catch { /* không đọc được bộ nhớ thì vẫn hiện */ }
  seen = opens < OPENS;
  return seen;
}

export function holdHintDone(store = globalThis.localStorage) {
  seen = false;
  try { store.setItem(KEY, String(OPENS)); } catch { /* lần mở sau nhắc lại cũng không sao */ }
}

/** Chỉ dùng trong bài kiểm: coi như app vừa mở lại. */
export const resetHoldHint = () => { seen = null; };
