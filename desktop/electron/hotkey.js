/** Phím gọi Lumi từ bất kỳ cửa sổ nào. Windows chỉ cho một app giữ mỗi tổ hợp phím, nên phải có phím dự phòng. */
const DEFAULT_HOTKEY = 'Alt+Space';
const FALLBACK_HOTKEY = 'Ctrl+Alt+Space';
const RESERVED = ['Ctrl+Alt+K', 'Ctrl+Shift+G']; // hai phím app đã dùng

/** Dạng chuẩn "Ctrl+Alt+Shift+Win+Phím", chuỗi rỗng nếu thiếu phím bổ trợ hoặc trùng phím của app. */
function clean(text) {
  const parts = String(text || '').split('+').map((p) => p.trim()).filter(Boolean);
  const key = parts.pop() || '';
  const mods = ['Ctrl', 'Alt', 'Shift', 'Win'].filter((m) => parts.includes(m));
  if (!/^(?:[A-Z0-9]|F(?:[1-9]|1\d|2[0-4])|Space|Up|Down|Left|Right|Home|End|Insert|PageUp|PageDown)$/.test(key)) return '';
  if (mods.length !== parts.length || !mods.some((m) => m !== 'Shift')) return '';
  const full = [...mods, key].join('+');
  return RESERVED.includes(full) ? '' : full;
}

const accelerator = (combo) => combo.replace('Win', 'Super').replace('Ctrl', 'Control');

/** Giữ phím `wanted`; app khác đang giữ thì lấy phím dự phòng. Trả về phím đang dùng được, hoặc chuỗi rỗng. */
function hold(globalShortcut, wanted, onPress) {
  for (const combo of new Set([clean(wanted) || DEFAULT_HOTKEY, FALLBACK_HOTKEY])) {
    try {
      if (globalShortcut.register(accelerator(combo), onPress)) return combo;
    } catch (_) {} // tổ hợp mà Windows không nhận
  }
  return '';
}

const release = (globalShortcut, combo) => { if (combo) globalShortcut.unregister(accelerator(combo)); };

module.exports = { DEFAULT_HOTKEY, FALLBACK_HOTKEY, clean, hold, release };
