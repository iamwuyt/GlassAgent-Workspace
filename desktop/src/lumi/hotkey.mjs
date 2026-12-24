/** Tổ hợp phím vừa bấm, viết theo khuôn của electron/hotkey.js. Chuỗi rỗng khi mới chỉ bấm phím bổ trợ. */
const NAMES = { ' ': 'Space', ArrowUp: 'Up', ArrowDown: 'Down', ArrowLeft: 'Left', ArrowRight: 'Right' };

export function comboOf(e) {
  const typed = /^(?:Key|Digit)(.)$/.exec(e.code || '')?.[1]; // theo phím bấm, không theo chữ mà bộ gõ tiếng Việt tạo ra
  const key = typed || NAMES[e.key] || (/^(?:F\d+|Home|End|Insert|PageUp|PageDown)$/.test(e.key) ? e.key : '');
  if (!key) return '';
  return [e.ctrlKey && 'Ctrl', e.altKey && 'Alt', e.shiftKey && 'Shift', e.metaKey && 'Win', key].filter(Boolean).join('+');
}

/** "Alt+Space" thành "Alt + Phím cách" để hiện trong Cài đặt. */
export const showCombo = (combo) => combo.split('+').join(' + ').replace('Space', 'Phím cách');
