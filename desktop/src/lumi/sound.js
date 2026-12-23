import data from './sounds.json';
import { createSound } from './soundEngine.mjs';

export const sound = createSound(data, () => {
  const AC = window.AudioContext || window.webkitAudioContext;
  return AC ? new AC() : null;
});

const percent = (v, fallback) => {
  const n = Number(v ?? fallback);
  return Math.max(0, Math.min(100, Number.isFinite(n) ? n : fallback)) / 100;
};

/** Cài đặt đã lưu thành tùy chọn của bộ phát âm. */
export function soundOptions(settings = {}) {
  return {
    enabled: settings.glass_sound !== false,
    timbre: ['glass', 'water', 'minimal'].includes(settings.sound_timbre) ? settings.sound_timbre : 'glass',
    volume: percent(settings.sound_volume, 75),
    musicVolume: percent(settings.music_volume, 62),
  };
}
