/** Ghi âm khi giữ nút gửi. Đoạn ghi đổi thành WAV 16 kHz một kênh, định dạng mọi nguồn nhận giọng nói đều đọc được. */

export const HOLD_MS = 350; // giữ lâu hơn mức này mới tính là muốn nói
const MIN_SECONDS = 0.4;
const MAX_SECONDS = 120;
const RATE = 16000;

/** Mẫu âm thanh từ -1 đến 1 thành tệp WAV PCM 16 bit. */
export function encodeWav(samples, rate = RATE) {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const text = (at, s) => [...s].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  text(0, 'RIFF');
  view.setUint32(4, 36 + samples.length * 2, true);
  text(8, 'WAVEfmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  text(36, 'data');
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((v, i) => view.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, v)) * 32767), true));
  return view.buffer;
}

async function toWav(blob) {
  const ctx = new AudioContext();
  try {
    const sound = await ctx.decodeAudioData(await blob.arrayBuffer());
    if (sound.duration < MIN_SECONDS) return null;
    const off = new OfflineAudioContext(1, Math.ceil(sound.duration * RATE), RATE);
    const src = off.createBufferSource();
    src.buffer = sound;
    src.connect(off.destination);
    src.start();
    return encodeWav((await off.startRendering()).getChannelData(0));
  } finally {
    ctx.close();
  }
}

const MIC_ERRORS = {
  NotAllowedError: 'Windows đang chặn micro. Mở Cài đặt Windows, mục Quyền riêng tư, Micro để cho phép.',
  NotFoundError: 'Máy chưa có micro nào.',
  NotReadableError: 'Micro đang được ứng dụng khác dùng.',
};

/** Bắt đầu ghi. `stop()` trả về tệp WAV, hoặc null nếu nói quá ngắn. */
export async function record() {
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (err) {
    throw new Error(MIC_ERRORS[err?.name] || 'Chưa mở được micro.');
  }
  const chunks = [];
  const recorder = new MediaRecorder(stream);
  recorder.ondataavailable = (e) => chunks.push(e.data);
  const ended = new Promise((resolve) => { recorder.onstop = resolve; });
  const close = () => {
    if (recorder.state !== 'inactive') recorder.stop();
    stream.getTracks().forEach((t) => t.stop());
  };
  recorder.start();
  const limit = setTimeout(close, MAX_SECONDS * 1000);
  return {
    async stop() {
      clearTimeout(limit);
      close();
      await ended;
      return toWav(new Blob(chunks, { type: recorder.mimeType }));
    },
  };
}
