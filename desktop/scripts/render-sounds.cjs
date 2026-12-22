// Kết xuất mọi tiếng của Lumi ra tệp .m4a cho app Android và iPhone (thư mục sounds/ của repo glassagent-android).
// Chạy trong desktop/: node scripts/render-sounds.cjs <thư mục ra>. Cần ffmpeg và trình duyệt của Playwright (npx playwright install chromium).
const { chromium } = require('playwright');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');

(async () => {
  const out = process.argv[2];
  if (!out) throw new Error('Thiếu thư mục ra');
  fs.mkdirSync(out, { recursive: true });
  const D = path.join(__dirname, '../src/lumi/');
  const b = await chromium.launch(); const p = await b.newPage();
  const src = fs.readFileSync(D + 'soundEngine.mjs', 'utf8') + '\nwindow.schedule = schedule;';
  await p.setContent('<html></html>'); await p.addScriptTag({ type: 'module', content: src });
  await p.waitForFunction(() => window.schedule);
  const data = JSON.parse(fs.readFileSync(D + 'sounds.json'));
  const jobs = [];
  for (const t of ['glass', 'water', 'minimal']) for (const [id, s] of Object.entries(data.sfx)) jobs.push([`${t}_${id}`, s, t, false]);
  for (const [id, s] of Object.entries(data.tracks)) jobs.push([`track_${id}`, s, 'glass', true]);
  for (const [name, s, timbre, music] of jobs) {
    const r = await p.evaluate(async ([s, timbre, music]) => {
      const ends = s.play.map((e) => (e[0] === 'air' ? e[1] + e[2] : e[2] + e[3])); const sec = Math.max(...ends) + 0.05;
      const c = new OfflineAudioContext(1, Math.ceil(sec * 44100), 44100);
      window.schedule(c, c.destination, s.play, { timbre, volume: 1, music }, 0);
      const d = (await c.startRendering()).getChannelData(0);
      let peak = 0, sum = 0; const i16 = new Int16Array(d.length);
      for (let i = 0; i < d.length; i++) { peak = Math.max(peak, Math.abs(d[i])); sum += d[i] * d[i]; i16[i] = Math.max(-1, Math.min(1, d[i])) * 32767; }
      let bin = ''; const u = new Uint8Array(i16.buffer); for (let i = 0; i < u.length; i += 8192) bin += String.fromCharCode(...u.subarray(i, i + 8192));
      return { sec, peak, rms: Math.sqrt(sum / d.length), pcm: btoa(bin) };
    }, [s, timbre, music]);
    const pcm = Buffer.from(r.pcm, 'base64'); const h = Buffer.alloc(44);
    h.write('RIFF', 0); h.writeUInt32LE(36 + pcm.length, 4); h.write('WAVEfmt ', 8); h.writeUInt32LE(16, 16); h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22); h.writeUInt32LE(44100, 24); h.writeUInt32LE(88200, 28); h.writeUInt16LE(2, 32); h.writeUInt16LE(16, 34); h.write('data', 36); h.writeUInt32LE(pcm.length, 40);
    // Âm lượng để nguyên mức 100%, app tự giảm theo Cài đặt.
    execFileSync('ffmpeg', ['-v', 'error', '-y', '-f', 'wav', '-i', '-', '-c:a', 'aac', '-b:a', '56k', '-movflags', '+faststart', path.join(out, `${name}.m4a`)], { input: Buffer.concat([h, pcm]) });
    if (name.startsWith('glass') || name.startsWith('track')) console.log(name.padEnd(26), r.sec.toFixed(2), 'đỉnh', r.peak.toFixed(3), 'rms', r.rms.toFixed(4));
  }
  await b.close();
})();
