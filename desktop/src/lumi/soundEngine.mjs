/**
 * Bộ phát âm của Lumi: tổng hợp trực tiếp bằng Web Audio, không dùng tệp ghi âm và không có giọng nói.
 * Công thức từng tiếng nằm trong sounds.json, lấy nguyên từ maket. Mỗi phần tử là một trong ba dạng:
 *   ["tone", tần số, bắt đầu, dài, âm lượng, dạng sóng, trượt tới, thời gian vào]
 *   ["pad", [các tần số], bắt đầu, dài, âm lượng]
 *   ["air", bắt đầu, dài, âm lượng, tần số đầu, tần số cuối]
 * Mọi bản nhạc chỉ phát một lần rồi tự hết.
 */
const SILENT = 0.0001;
const audible = (v) => Math.max(0.0002, v);

export const TIMBRES = [
  { id: 'glass', name: 'Thủy tinh' },
  { id: 'water', name: 'Giọt nước' },
  { id: 'minimal', name: 'Tối giản' },
];

const SFX_CUTOFF = { glass: 4600, water: 1900, minimal: 1450 };

function envelope(ctx, peak, now, attack, duration) {
  const g = ctx.createGain();
  g.gain.setValueAtTime(SILENT, now);
  g.gain.exponentialRampToValueAtTime(audible(peak), now + attack);
  g.gain.exponentialRampToValueAtTime(SILENT, now + duration);
  return g;
}

function lowpass(ctx, freq, now) {
  const f = ctx.createBiquadFilter();
  f.type = 'lowpass';
  f.frequency.setValueAtTime(freq, now);
  return f;
}

function tone(ctx, out, t0, o, [freq, at, dur, gain, type, slide, attack]) {
  const now = t0 + at;
  const osc = ctx.createOscillator();
  osc.type = type || (!o.music && o.timbre === 'water' ? 'triangle' : 'sine');
  osc.frequency.setValueAtTime(Math.max(40, freq), now);
  if (slide) osc.frequency.exponentialRampToValueAtTime(Math.max(40, slide), now + dur);
  const peak = gain * o.volume * (!o.music && o.timbre === 'minimal' ? 0.68 : 1);
  const atk = Math.min(dur * 0.45, attack || 0.014);
  osc.connect(lowpass(ctx, o.music ? 2100 : SFX_CUTOFF[o.timbre], now)).connect(envelope(ctx, peak, now, atk, dur)).connect(out);
  osc.start(now);
  osc.stop(now + dur + 0.03);
  if (o.music || o.timbre !== 'glass' || type) return [osc];

  // Chất thủy tinh có thêm một bồi âm cao gấp đôi.
  const over = ctx.createOscillator();
  over.frequency.setValueAtTime(freq * 2, now);
  if (slide) over.frequency.exponentialRampToValueAtTime(Math.max(80, slide * 2), now + dur);
  over.connect(envelope(ctx, peak * 0.22, now, atk, dur * 0.78)).connect(out);
  over.start(now);
  over.stop(now + dur + 0.02);
  return [osc, over];
}

function pad(ctx, out, t0, o, [freqs, at, dur, gain]) {
  const now = t0 + at;
  const atk = Math.min(0.65, dur * 0.32);
  const rel = Math.min(0.95, dur * 0.42);
  const each = (gain / freqs.length) * o.volume * (!o.music && o.timbre === 'minimal' ? 0.7 : 1);
  return freqs.map((f, i) => {
    const osc = ctx.createOscillator();
    osc.type = i % 2 ? 'triangle' : 'sine';
    osc.frequency.setValueAtTime(f, now);
    osc.detune.setValueAtTime((i - 1) * 4.5, now);
    const filter = lowpass(ctx, 520, now);
    filter.frequency.exponentialRampToValueAtTime(o.music ? 1500 : o.timbre === 'glass' ? 2400 : 1200, now + atk);
    filter.frequency.exponentialRampToValueAtTime(480, now + dur);
    const g = ctx.createGain();
    g.gain.setValueAtTime(SILENT, now);
    g.gain.exponentialRampToValueAtTime(audible(each), now + atk);
    g.gain.setValueAtTime(audible(each * 0.85), Math.max(now + atk, now + dur - rel));
    g.gain.exponentialRampToValueAtTime(SILENT, now + dur);
    osc.connect(filter).connect(g).connect(out);
    osc.start(now);
    osc.stop(now + dur + 0.04);
    return osc;
  });
}

function air(ctx, out, t0, o, [at, dur, gain, from, to]) {
  const now = t0 + at;
  const buffer = ctx.createBuffer(1, Math.max(1, Math.floor(ctx.sampleRate * dur)), ctx.sampleRate);
  const data = buffer.getChannelData(0);
  for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * 0.65;
  const noise = ctx.createBufferSource();
  noise.buffer = buffer;
  const filter = ctx.createBiquadFilter();
  filter.type = 'bandpass';
  filter.Q.setValueAtTime(o.music ? 1.2 : 2.6, now);
  filter.frequency.setValueAtTime(from, now);
  filter.frequency.exponentialRampToValueAtTime(to, now + dur);
  noise.connect(filter).connect(envelope(ctx, gain * o.volume, now, dur * 0.35, dur)).connect(out);
  noise.start(now);
  noise.stop(now + dur + 0.03);
  return [noise];
}

const VOICES = { tone, pad, air };

/** Tiếng nền phát mãi cho tới khi tắt: `white` đều, `rain` trầm hơn và lấm tấm như hạt rơi. Vòng lặp 6 giây nối liền mạch. */
function loopNoise(ctx, out, kind, volume) {
  const n = ctx.sampleRate * 6;
  const buffer = ctx.createBuffer(1, n, ctx.sampleRate);
  const data = buffer.getChannelData(0);
  let low = 0;
  let drop = 0;
  for (let i = 0; i < n; i++) {
    const w = Math.random() * 2 - 1;
    if (kind === 'white') { data[i] = w * 0.3; continue; }
    low += (w - low) * 0.08;
    drop = Math.random() < 0.0009 ? 0.5 * Math.random() : drop * 0.994;
    data[i] = low * 0.9 + w * (0.05 + drop * 0.35);
  }
  const join = Math.floor(ctx.sampleRate / 4);
  for (let i = 0; i < join; i++) data[n - join + i] = data[n - join + i] * (1 - i / join) + data[join - 1 - i] * (i / join);
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  source.loop = true;
  const g = ctx.createGain();
  g.gain.setValueAtTime(SILENT, ctx.currentTime);
  g.gain.exponentialRampToValueAtTime(audible(volume), ctx.currentTime + 1.2);
  source.connect(lowpass(ctx, kind === 'white' ? 6000 : 3800, ctx.currentTime)).connect(g).connect(out);
  source.start();
  return source;
}

const BAR = 4;

/** Máy đếm nhịp: một ô nhịp 4 phách lặp mãi, phách đầu cao hơn. Lặp bằng chính bộ phát âm nên không trễ dần như đếm bằng setInterval. */
function loopBeat(ctx, out, bpm, volume) {
  const gap = Math.round((ctx.sampleRate * 60) / bpm);
  const buffer = ctx.createBuffer(1, gap * BAR, ctx.sampleRate);
  const data = buffer.getChannelData(0);
  const length = Math.min(gap, Math.floor(ctx.sampleRate * 0.06));
  for (let b = 0; b < BAR; b++) {
    const freq = b ? 1100 : 1650;
    for (let i = 0; i < length; i++) data[b * gap + i] = Math.sin((i / ctx.sampleRate) * Math.PI * 2 * freq) * Math.exp(-i / (ctx.sampleRate * 0.012)) * volume;
  }
  const source = ctx.createBufferSource();
  source.buffer = buffer;
  source.loop = true;
  source.connect(out);
  source.start();
  return source;
}

/** Lên lịch một công thức vào `ctx`, trả về các nguồn âm. Dùng được cả với OfflineAudioContext. */
export function schedule(ctx, out, play, options, t0 = ctx.currentTime) {
  return play.flatMap(([kind, ...args]) => VOICES[kind](ctx, out, t0, options, args));
}

export function createSound(data, makeContext) {
  const options = { enabled: false, timbre: 'glass', volume: 0.75, musicVolume: 0.62 };
  const live = { sfx: new Set(), music: new Set() };
  const lastAt = new Map();
  let ctx = null;
  let ambient = null;
  let beating = null;

  /** `asked`: chính người dùng vừa bảo phát, nên vẫn kêu dù tiếng của app đang tắt. */
  function start(kind, play, volume, asked = false) {
    if ((!options.enabled && !asked) || volume <= 0.01) return false;
    try {
      ctx = ctx || makeContext();
      if (!ctx) return false;
      if (ctx.state === 'suspended') ctx.resume();
      const music = kind === 'music';
      for (const node of schedule(ctx, ctx.destination, play, { timbre: options.timbre, volume, music })) {
        live[kind].add(node);
        node.onended = () => live[kind].delete(node);
      }
      return true;
    } catch (_) {
      return false; // Máy không có loa hoặc trình duyệt chặn: app vẫn chạy bình thường.
    }
  }

  function halt(kind) {
    live[kind].forEach((node) => { try { node.stop(); } catch (_) {} });
    live[kind].clear();
  }

  return {
    data,
    configure(next) {
      Object.assign(options, next);
      if (!options.enabled) this.stop();
    },
    /** Hiệu ứng ngắn theo thao tác. Cùng một tiếng gọi dồn dập trong 80 ms chỉ phát một lần. */
    sfx(id) {
      const s = data.sfx[id];
      const now = Date.now();
      if (!s || now - (lastAt.get(id) || 0) < 80) return false;
      lastAt.set(id, now);
      return start('sfx', s.play, options.volume);
    },
    /** Nhạc theo tác vụ, phát đúng một lần. Bản mới thay bản đang phát. */
    track(id) {
      const s = data.tracks[id];
      if (!s) return false;
      halt('music');
      return start('music', s.play, options.musicVolume);
    },
    stopMusic() { halt('music'); },
    /** Phát một công thức mà người dùng vừa gọi đích danh. */
    ring(play) { return start('sfx', play, options.volume || 0.75, true); },
    /** Bật tiếng nền `rain` hoặc `white`; giá trị khác là tắt. Trả về true khi đang phát. */
    noise(kind) {
      try { ambient?.stop(); } catch (_) {}
      ambient = null;
      if (kind !== 'rain' && kind !== 'white') return false;
      try {
        ctx = ctx || makeContext();
        if (!ctx) return false;
        if (ctx.state === 'suspended') ctx.resume();
        ambient = loopNoise(ctx, ctx.destination, kind, options.musicVolume || 0.62);
        return true;
      } catch (_) {
        return false;
      }
    },
    /** Bật máy đếm nhịp; không có `bpm` là tắt. Trả về true khi đang đếm. */
    beat(bpm) {
      try { beating?.stop(); } catch (_) {}
      beating = null;
      if (!bpm) return false;
      try {
        ctx = ctx || makeContext();
        if (!ctx) return false;
        if (ctx.state === 'suspended') ctx.resume();
        beating = loopBeat(ctx, ctx.destination, bpm, options.volume || 0.75);
        return true;
      } catch (_) {
        return false;
      }
    },
    /** Người dùng kéo nhạc nền về 0 nhưng vẫn để tiếng. */
    musicOff() { return options.enabled && options.musicVolume <= 0.01; },
    stop() { halt('sfx'); halt('music'); },
  };
}
