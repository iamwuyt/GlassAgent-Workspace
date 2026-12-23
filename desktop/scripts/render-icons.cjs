// Vẽ icon của cả ba app đúng như ô "Icon Android / PC / iOS" trong maket: ô 64 bo góc 18, viền 1, vòng nằm trong khung 48.
// Chạy trong desktop/: node scripts/render-icons.cjs [thư mục repo glassagent-android]. Cần trình duyệt của Playwright.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');

/** Gói nhiều ảnh PNG thành một tệp .ico. */
function toIco(images) {
  const head = Buffer.alloc(6 + 16 * images.length);
  head.writeUInt16LE(1, 2);
  head.writeUInt16LE(images.length, 4);
  let offset = head.length;
  images.forEach(({ size, png }, i) => {
    const at = 6 + 16 * i;
    head.writeUInt8(size % 256, at);
    head.writeUInt8(size % 256, at + 1);
    head.writeUInt16LE(1, at + 4);
    head.writeUInt16LE(32, at + 6);
    head.writeUInt32LE(png.length, at + 8);
    head.writeUInt32LE(offset, at + 12);
    offset += png.length;
  });
  return Buffer.concat([head, ...images.map((i) => i.png)]);
}

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const faces = fs.readFileSync(path.join(ROOT, 'src/lumi/faces.mjs'));
  const source = fs.readFileSync(path.join(ROOT, 'src/lumi/drawLumi.js'), 'utf8')
    .replace('./faces.mjs', `data:text/javascript;base64,${faces.toString('base64')}`);
  await page.setContent('<html></html>');
  await page.addScriptTag({ type: 'module', content: `${source}\nwindow.drawLumi = drawLumi;` });
  await page.waitForFunction(() => window.drawLumi);

  /**
   * tile: 'round' ô bo góc có viền như maket, 'full' phủ kín (hệ điều hành tự cắt góc), null nền trong.
   * box: tỉ lệ khung vòng so với ảnh, maket là 48/64.
   */
  const render = async (size, { tile = 'round', box = 48 / 64, mono = false, dark = false } = {}) => {
    const url = await page.evaluate(([n, tile, box, mono, dark]) => {
      const canvas = (w) => Object.assign(document.createElement('canvas'), { width: w, height: w });
      const N = Math.max(1024, n); // vẽ to rồi thu nhỏ cho nét mảnh không bị vỡ
      const big = canvas(N);
      const ctx = big.getContext('2d');
      if (tile) {
        const line = N / 64;
        const shape = (inset) => {
          ctx.beginPath();
          if (tile === 'round') ctx.roundRect(inset, inset, N - 2 * inset, N - 2 * inset, (N * 18) / 64 - inset);
          else ctx.rect(0, 0, N, N);
        };
        const g = ctx.createLinearGradient(0, 0, N, N);
        (dark ? ['#090d16', '#111827', '#2e1509'] : ['#ffffff', '#f1f5f9', '#fff7ed']).forEach((c, i) => g.addColorStop(i / 2, c));
        shape(0);
        ctx.fillStyle = g;
        ctx.fill();
        if (tile === 'round') {
          shape(line / 2);
          ctx.lineWidth = line;
          ctx.strokeStyle = dark ? 'rgba(255,255,255,0.2)' : 'rgba(203,213,225,0.8)';
          ctx.stroke();
        }
      }

      // Vòng tĩnh của maket: drawRing(t = 1.2, baseR 82, thick 1.15), khung thiết kế 260 đơn vị.
      const ring = canvas(Math.round(N * box));
      const c = ring.getContext('2d');
      const u = ring.width / 260;
      const mid = ring.width / 2;
      const [t, R, wob, thick] = [1.2, 82 * u, 4.8 * u, 1.15 * u];
      if (!mono) {
        const halo = c.createRadialGradient(mid, mid, R - 14 * u, mid, mid, R + 28 * u);
        const rgb = dark ? '139,92,246' : '56,189,248';
        halo.addColorStop(0, 'rgba(0,0,0,0)'); // maket cho quầng tan về đen trong suốt nên mép ngoài hơi xám
        halo.addColorStop(0.55, `rgba(${rgb},${dark ? 0.26 : 0.22})`);
        halo.addColorStop(1, 'rgba(0,0,0,0)');
        c.fillStyle = halo;
        c.fillRect(0, 0, ring.width, ring.width);
      }
      const stroke = (po, ro, k, width, style) => {
        c.beginPath();
        for (let i = 0; i < 416; i += 1) {
          const a = (i / 416) * Math.PI * 2;
          const r = R + ro * u + Math.sin(a * 3 + t * 1.45 + po) * wob * k
            + Math.cos(a * 5 - t * 1.1 + po * 1.7) * wob * 0.55 * k + Math.sin(a * 7 + t * 0.8) * wob * 0.24 * k;
          c.lineTo(mid + Math.cos(a) * r, mid + Math.sin(a) * r);
        }
        c.closePath();
        c.lineWidth = width * thick;
        c.strokeStyle = style;
        c.stroke();
      };
      stroke(0, 0, 1, 22, dark ? 'rgba(220,232,255,0.18)' : 'rgba(203,213,225,0.7)');
      c.globalCompositeOperation = dark ? 'screen' : 'source-over';
      [
        [0, -4.5, 9.5, 'rgba(56,189,248,0.84)', 'rgba(244,114,182,0.76)'],
        [1.5, 3.5, 8.5, 'rgba(167,139,250,0.78)', 'rgba(251,146,60,0.74)'],
        [3, 0, 6.5, 'rgba(255,255,255,0.92)', 'rgba(253,224,71,0.58)'],
      ].forEach(([po, ro, w, c1, c2], i) => {
        const a = t * 0.45 + i * 1.1;
        const [x, y] = [Math.cos(a) * R, Math.sin(a) * R];
        const g = c.createLinearGradient(mid + x, mid + y, mid - x, mid - y);
        g.addColorStop(0, c1);
        g.addColorStop(1, c2);
        stroke(po, ro, 1.04, w, g);
      });
      c.globalCompositeOperation = 'source-over';
      stroke(-0.4, 8, 1, 3, 'rgba(255,255,255,0.8)');
      if (mono) {
        c.globalCompositeOperation = 'source-in';
        c.fillStyle = '#fff';
        c.fillRect(0, 0, ring.width, ring.width);
      }
      ctx.drawImage(ring, (N - ring.width) / 2, (N - ring.width) / 2);

      // Thu nhỏ từng nửa một, vì giảm một lần xuống 16 hay 24 điểm ảnh sẽ mất nét.
      let from = big;
      while (from.width / 2 >= n) {
        const half = canvas(from.width / 2);
        half.getContext('2d').drawImage(from, 0, 0, half.width, half.width);
        from = half;
      }
      const out = canvas(n);
      const o = out.getContext('2d');
      o.imageSmoothingQuality = 'high';
      o.drawImage(from, 0, 0, n, n);
      return out.toDataURL('image/png');
    }, [size, tile, box, mono, dark]);
    return Buffer.from(url.split(',')[1], 'base64');
  };

  /** Hình chờ của widget: Lumi có mắt, vẽ bằng công thức trong app. */
  const lumi = async (size) => {
    const url = await page.evaluate((n) => {
      const out = Object.assign(document.createElement('canvas'), { width: n, height: n });
      const big = Object.assign(document.createElement('canvas'), { width: 1024, height: 1024 });
      window.drawLumi(big.getContext('2d'), 0.4, { eyes: 1, glow: 0.7 }); // 0.4 giây là lúc mắt đang mở
      const ctx = out.getContext('2d');
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(big, 0, 0, n, n);
      return out.toDataURL('image/png');
    }, size);
    return Buffer.from(url.split(',')[1], 'base64');
  };

  const save = (base, file, data) => {
    const to = path.join(base, file);
    fs.mkdirSync(path.dirname(to), { recursive: true });
    fs.writeFileSync(to, data);
    console.log(to, data.length);
  };

  save(ROOT, 'electron/icon.png', await render(512));
  save(ROOT, 'public/icon.png', await render(256));
  save(ROOT, 'src/assets/logo-glass-agent.png', await render(256));
  const sizes = [];
  for (const size of [16, 24, 32, 48, 64, 128, 256]) sizes.push({ size, png: await render(size) });
  save(ROOT, 'electron/icon.ico', toIco(sizes));

  const phone = process.argv[2];
  if (phone) {
    // Android chỉ hiện 72 trong 108 đơn vị ở giữa lớp vẽ, nên khung vòng thu lại theo tỉ lệ đó.
    const res = 'app/src/main/res/drawable-nodpi/';
    const layer = { tile: null, box: (48 / 64) * (72 / 108) };
    save(phone, `${res}ic_launcher_ring.png`, await render(432, layer));
    save(phone, `${res}ic_launcher_mono.png`, await render(432, { ...layer, mono: true }));
    save(phone, `${res}widget_lumi.png`, await lumi(320));
    // iPhone không nhận icon có kênh trong suốt; ảnh chụp trang thì không có kênh đó.
    const flat = await browser.newPage({ viewport: { width: 1024, height: 1024 } });
    for (const [file, dark] of [['icon.png', false], ['icon-dark.png', true]]) {
      const png = (await render(1024, { tile: 'full', dark })).toString('base64');
      await flat.setContent(`<body style="margin:0"><img src="data:image/png;base64,${png}">`);
      save(phone, `ios/App/Assets.xcassets/AppIcon.appiconset/${file}`, await flat.screenshot());
    }
  }
  await browser.close();
})();
