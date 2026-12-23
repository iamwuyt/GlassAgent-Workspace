// Vẽ icon của cả ba app từ đúng công thức vòng Lumi (vòng tĩnh, không mắt).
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

  /** tile: 'round' bo góc, 'full' phủ kín (hệ điều hành tự cắt), null nền trong. ring: tỉ lệ vòng so với ô. */
  const render = async (size, { tile = 'round', ring = 0.95, mono = false, eyes = 0 } = {}) => {
    const url = await page.evaluate(([n, kind, k, white, eyes]) => {
      const canvas = (w) => Object.assign(document.createElement('canvas'), { width: w, height: w });
      const out = canvas(n);
      const ctx = out.getContext('2d');
      if (kind) {
        ctx.beginPath();
        if (kind === 'round') ctx.roundRect(0, 0, n, n, n * 0.23);
        else ctx.rect(0, 0, n, n);
        const g = ctx.createLinearGradient(0, 0, n, n);
        g.addColorStop(0, '#ffffff');
        g.addColorStop(0.55, '#f1f5f9');
        g.addColorStop(1, '#fff7ed');
        ctx.fillStyle = g;
        ctx.fill();
      }
      const big = canvas(Math.max(1024, Math.round(n * k))); // vẽ to rồi thu nhỏ cho nét mảnh không bị vỡ
      window.drawLumi(big.getContext('2d'), eyes ? 0.4 : 0.9, { // 0.4 giây là lúc mắt đang mở
         eyes, glow: white ? 0 : 0.7 });
      if (white) {
        const c = big.getContext('2d');
        c.globalCompositeOperation = 'source-in';
        c.fillStyle = '#fff';
        c.fillRect(0, 0, big.width, big.width);
      }
      ctx.imageSmoothingQuality = 'high';
      const d = n * k;
      ctx.drawImage(big, (n - d) / 2, (n - d) / 2, d, d);
      return out.toDataURL('image/png');
    }, [size, tile, ring, mono, eyes]);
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
  const sizes = [];
  // Cỡ nhỏ thì vòng chiếm gần hết ô để còn nhìn ra trên thanh tác vụ.
  for (const size of [16, 24, 32, 48, 64, 128, 256]) sizes.push({ size, png: await render(size, { ring: size <= 32 ? 1.2 : size <= 64 ? 1.08 : 0.95 }) });
  save(ROOT, 'electron/icon.ico', toIco(sizes));

  const phone = process.argv[2];
  if (phone) {
    const res = 'app/src/main/res/drawable-nodpi/';
    save(phone, `${res}ic_launcher_ring.png`, await render(432, { tile: null, ring: 0.76 }));
    save(phone, `${res}ic_launcher_mono.png`, await render(432, { tile: null, ring: 0.76, mono: true }));
    save(phone, `${res}widget_lumi.png`, await render(320, { tile: null, ring: 1, eyes: 1 })); // hình chờ và hình xem trước của widget
    // iPhone không nhận icon có kênh trong suốt; ảnh chụp trang thì không có kênh đó.
    const flat = await browser.newPage({ viewport: { width: 1024, height: 1024 } });
    await flat.setContent(`<body style="margin:0"><img src="data:image/png;base64,${(await render(1024, { tile: 'full', ring: 0.92 })).toString('base64')}">`);
    save(phone, 'ios/App/Assets.xcassets/AppIcon.appiconset/icon.png', await flat.screenshot());
  }
  await browser.close();
})();
