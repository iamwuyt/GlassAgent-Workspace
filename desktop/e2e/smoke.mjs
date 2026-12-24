// Kiểm thử giao diện GlassAgent trên trình duyệt thật (Playwright) với backend chạy LLM giả lập.
// Chuẩn bị: backend/tests/e2e_server.py chạy ở 127.0.0.1:8765 và `vite preview` ở 127.0.0.1:5173,
// cùng biến GLASS_AUTH_TOKEN. Chạy: node e2e/smoke.mjs
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');

const TOKEN = process.env.GLASS_AUTH_TOKEN || 'e2e-token-0123456789abcdef';
const UI = process.env.GLASS_UI_URL || 'http://127.0.0.1:5173/';
const API = 'http://127.0.0.1:8765';
const SHOTS = process.env.GLASS_SHOTS || '';

async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    ...opts,
    headers: { 'Content-Type': 'application/json', 'X-Glass-Token': TOKEN, ...(opts.headers || {}) },
  });
  const data = await res.json();
  assert.ok(res.ok, `${path} -> ${res.status} ${JSON.stringify(data)}`);
  return data;
}

const results = [];
async function step(name, fn) {
  const t0 = Date.now();
  try {
    await fn();
    results.push(`✓ ${name} (${Date.now() - t0}ms)`);
  } catch (err) {
    results.push(`✗ ${name}: ${err.message.split('\n')[0]}`);
    await shot('FAIL-' + name.replace(/[^a-zA-Z0-9]+/g, '_'));
    throw err;
  }
}

const browser = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] });
const page = await browser.newPage({ viewport: { width: 1280, height: 820 } });
const pageErrors = [];
page.on('pageerror', (e) => pageErrors.push(e.message));
page.on('console', (m) => {
  // Lỗi tải ảnh nền từ mạng ngoài không phải lỗi của app
  if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) pageErrors.push(m.text());
});
// Đếm số lần phát tiếng để kiểm tra âm thanh mà không cần loa.
await page.addInitScript(() => {
  window.__tones = 0;
  const start = OscillatorNode.prototype.start;
  OscillatorNode.prototype.start = function counted(...args) { window.__tones += 1; return start.apply(this, args); };
});
await page.addInitScript((tok) => {
  // Electron thật trả đường dẫn đầy đủ của tệp; trên trình duyệt thì ghép với thư mục tệp mẫu.
  window.glassElectron = { onSummon: (fn) => { window.__summon = fn; }, getAuthToken: () => tok, notify: (n) => { (window.__notes ||= []).push(n); }, setTrayState: (s) => { window.__tray = s; }, getPathForFile: (f) => window.__e2eDir + '/' + f.name };
}, TOKEN);

async function shot(name) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

// Cài đặt là một danh sách bên trái; vài trang nằm trong trang khác.
const NAV = '.set > nav';
const PARENTS = { 'Chế độ Key API': 'API Key', 'Quy trình có sẵn': 'Kĩ Năng', 'Lịch chạy': 'Kĩ Năng', 'Cổng kết nối MCP': 'Kĩ Năng' };
const pageTitle = (name) => page.locator('.set-page h2').getByText(name, { exact: true });

/** Thanh bên chứa danh sách phiên, ô tìm và nút Cài đặt. */
async function openHistory() {
  const opener = page.getByTitle('Mở lịch sử cuộc trò chuyện'); // chỉ có khi thanh bên đang thu lại
  if (await opener.count()) await opener.click();
}

async function openSettings(label) {
  await openHistory();
  await page.getByRole('button', { name: 'Cài đặt', exact: true }).click();
  await page.locator(NAV).waitFor();
  if (!label) return;
  const parent = PARENTS[label];
  await page.locator(NAV).getByRole('button', { name: parent || label }).click();
  if (parent) await page.locator('.set-page .set-row').filter({ hasText: label }).click();
  await pageTitle(label).waitFor();
}

/** Bấm một lựa chọn trên hàng có tên cho trước. */
const pickChoice = (row, name) => page.getByRole('radiogroup', { name: row }).getByText(name, { exact: true }).click();

async function closeSettings() {
  await page.getByLabel('Đóng cài đặt').click();
  await page.locator(NAV).waitFor({ state: 'detached' });
}

const countReplies = () => page.evaluate(() => document.body.innerText.split('[giả lập').length - 1);

async function sendAndWait(text) {
  const before = await countReplies();
  const box = page.locator('textarea').first();
  await box.fill(text);
  await page.getByTitle('Gửi lệnh').click();
  await page.waitForFunction(
    (n) => document.body.innerText.split('[giả lập').length - 1 > n,
    before,
    { timeout: 20000 },
  );
  // chờ lượt chạy kết thúc (nút Gửi dùng lại được) trước bước tiếp theo
  await page.waitForTimeout(600);
}

async function newChat() {
  await page.getByTitle('Cuộc trò chuyện mới').click();
  await page.waitForTimeout(300);
}

async function setMode(label) {
  await page.getByTestId('lumi-mode').click();
  await page.getByRole('menuitemradio', { name: label === 'Trò chuyện' ? /^Chat/ : new RegExp(`^${label}`) }).click();
  await page.getByRole('menuitemradio').first().waitFor({ state: 'detached' });
}

/** Các nút phụ nằm trong nút "+". */
async function openPlus() {
  await page.getByTestId('lumi-plus').click();
}

/** Giới hạn thời gian, cách duyệt, model, Key API... nằm trong Tùy chọn của nút "+". */
async function openOptions() {
  await openPlus();
  await page.getByTestId('lumi-options').click();
}

async function closePlus() {
  if (await page.getByRole('menu').count()) await page.keyboard.press('Escape');
}

async function toggleThinking() {
  await openPlus();
  await page.getByTitle('Suy nghĩ chuyên sâu từng bước trước khi trả lời').click();
  await closePlus();
}

try {
  // Dữ liệu: 3 key (1 Groq + 2 Gemini), chế độ Key API tắt
  const keys = [];
  for (const [provider, label, key] of [['groq', 'Groq chính', 'gsk_e2e_coord'], ['gemini', 'Gemini 1', 'AIza_e2e_1'], ['gemini', 'Gemini 2', 'AIza_e2e_2']]) {
    const r = await api('/api/keys', { method: 'POST', body: JSON.stringify({ provider, label, api_key: key }) });
    keys.push(`${provider}:${r.key_id}`);
  }
  await api('/api/settings', { method: 'PUT', body: JSON.stringify({ key_roles_enabled: false, coordinator_key: '', app_mode: 'pro', ai_profile: 'thorough' }) });

  await step('Mở app, không có lỗi', async () => {
    await page.goto(UI);
    await page.locator('textarea').first().waitFor();
    await page.getByTestId('lumi-intro').waitFor();
    await page.waitForTimeout(800);
    await shot('01-intro');
  });

  await step('Lần đầu: bỏ qua mở đầu, xem đủ 8 bước, mở lại thì vào thẳng', async () => {
    const intro = page.getByTestId('lumi-intro');
    const tour = page.getByTestId('lumi-tour');
    await intro.getByRole('button', { name: 'Bỏ qua' }).click();
    await intro.waitFor({ state: 'detached' });
    for (let i = 1; i <= 8; i += 1) {
      await tour.getByText(`${i}/8`, { exact: true }).waitFor();
      await tour.getByRole('button', { name: i < 8 ? 'Tiếp theo' : 'Hoàn tất' }).click();
    }
    await tour.waitFor({ state: 'detached' });
    await page.waitForTimeout(300);
    assert.equal((await api('/api/config')).settings.tour_done, true);

    await page.reload();
    await page.locator('textarea').first().waitFor();
    await page.waitForTimeout(800);
    assert.equal(await intro.count() + await tour.count(), 0, 'đã xem rồi thì không chiếu lại');
    await shot('01-home');

    await openSettings('Hướng dẫn');
    await page.getByRole('button', { name: 'Xem lại hướng dẫn từng bước' }).click();
    await tour.waitFor();
    await page.keyboard.press('Escape');
    await tour.waitFor({ state: 'detached' });
  });

  await step('Mặc định là giao diện Lumi: nền trắng, có lời chào', async () => {
    const { settings } = await api('/api/config');
    assert.deepEqual([settings.theme_pack, settings.lumi_look, settings.lumi_wallpaper], ['lumi', 'light', 'white']);

    // Âm thanh: chạm vào Lumi thì có tiếng, tắt công tắc thì im.
    const tones = () => page.evaluate(() => window.__tones);
    await newChat();
    await page.waitForTimeout(400);
    let before = await tones();
    await page.getByTestId('lumi-poke').click({ force: true });
    assert.ok((await tones()) > before, 'chạm vào Lumi phải có tiếng');
    await openSettings('Giao diện');
    const soundSwitch = page.getByLabel('Tiếng của Lumi');
    await soundSwitch.click();
    await page.getByTestId('sound-volume').waitFor({ state: 'detached' });
    await closeSettings();
    before = await tones();
    await page.getByTestId('lumi-poke').click({ force: true });
    await page.waitForTimeout(150);
    assert.equal(await tones(), before, 'đã tắt âm thanh thì phải im');
    await openSettings('Giao diện');
    await soundSwitch.click();
    await page.getByTestId('sound-volume').waitFor();
    await closeSettings();
    await page.locator('.stage.theme-pack-lumi.lumi-light .lumi-greeting').waitFor();
  });

  await step('Màu mắt, hình nền tự đổi theo giờ và theo chế độ, Code Web có sẵn ở chế độ Cơ bản', async () => {
    await openSettings('Giao diện');
    const saved = async (key, value) => { for (let i = 0; i < 40; i += 1) { if ((await api('/api/config')).settings[key] === value) return; await page.waitForTimeout(50); } assert.fail(`${key} chưa lưu`); };
    await pickChoice('Màu mắt', 'Trắng');
    await saved('lumi_eyes', 'white');
    await pickChoice('Màu mắt', 'Tự động');
    await saved('lumi_eyes', 'auto');
    await pickChoice('Hình nền', 'Theo chế độ');
    await saved('lumi_wallpaper_auto', 'mode');
    await closeSettings();
    const back = () => page.locator('.lumi-backdrop').getAttribute('style');
    const chat = await back();
    await setMode('Code Web');
    assert.notEqual(await back(), chat, 'đổi chế độ thì hình nền phải đổi');
    await setMode('Chat');
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ lumi_wallpaper_auto: 'time' }) });
    await page.reload();
    await page.locator('.lumi-greeting').waitFor();
    assert.notEqual(await back(), chat);
    await shot('wallpaper-time');
    await openSettings('Giao diện');
    await page.locator('.set-walls button').first().click();
    await saved('lumi_wallpaper_auto', 'off');
    await closeSettings();
  });

  await step('Nút Key API có trong menu của thanh chat, đang tắt', async () => {
    await openOptions();
    const chip = page.getByTestId('key-mode-chip');
    await chip.waitFor();
    assert.ok(!(await chip.getAttribute('class')).includes('active'));
    await closePlus();
  });

  await step('Mở mọi trang Cài đặt không lỗi, mỗi trang nhiều nhất một nút cam', async () => {
    const look = async (name) => {
      await pageTitle(name).waitFor();
      await page.waitForTimeout(100);
      assert.ok((await page.locator('.set-main').count()) <= 1, `${name} có hơn một nút cam`);
      await shot(`02-cai-dat-${name}`);
    };
    await openSettings();
    const list = page.locator(`${NAV} div button`);
    const names = await list.allInnerTexts();
    assert.deepEqual(names.map((n) => n.trim()), ['Model', 'API Key', 'Hạn mức', 'Thiết bị', 'An toàn', 'Giao diện', 'Kĩ Năng', 'Lumi đã học', 'Nhật ký', 'Hướng dẫn', 'Báo lỗi', 'Cập nhật']);
    for (let i = 0; i < names.length; i += 1) {
      await list.nth(i).click();
      await look(names[i].trim());
    }
    for (const [name, parent] of Object.entries(PARENTS)) {
      await page.locator(NAV).getByRole('button', { name: parent }).click();
      await page.locator('.set-page .set-row').filter({ hasText: name }).click();
      await look(name);
      await page.locator('.set-back').click();
      await pageTitle(parent).waitFor();
    }
    await closeSettings();
  });

  await step('Cổng kết nối MCP: thêm máy chủ, xem tầng từng công cụ, nâng lên Cần duyệt, tắt và xóa', async () => {
    await openSettings('Cổng kết nối MCP');
    await page.getByRole('button', { name: 'Thêm máy chủ' }).click();
    await page.getByRole('radiogroup', { name: 'Mẫu máy chủ' }).getByText('GitHub', { exact: true }).click();
    assert.equal(await page.getByLabel('Mã truy cập GitHub').getAttribute('type'), 'password');
    await shot('05-mcp-them');
    await page.getByRole('radiogroup', { name: 'Mẫu máy chủ' }).getByText('Dán cấu hình', { exact: true }).click();
    const fake = new URL('../../backend/tests/fake_mcp.py', import.meta.url).pathname;
    await page.getByLabel('JSON của máy chủ MCP').fill(JSON.stringify({ mcpServers: { 'Ghi chú': { command: process.env.PYTHON || 'python3', args: [fake, 'stdio', 'modern'], env: { NOTE_TOKEN: 'khong-duoc-hien-ra' } } } }));
    await page.getByRole('button', { name: 'Kết nối', exact: true }).click();
    const server = page.getByTestId('mcp-server');
    await server.getByText('11 công cụ').waitFor();
    await server.getByRole('button', { name: /^Ghi chú/ }).click();
    await server.getByRole('button', { name: 'search: An toàn' }).click();
    await server.getByRole('button', { name: 'search: Cần duyệt' }).waitFor();
    assert.equal(await server.getByRole('button', { name: /create_payment/ }).count(), 0, 'công cụ Tầng Đỏ không đổi được');
    await shot('05-mcp');
    assert.ok(!(await page.content()).includes('khong-duoc-hien-ra'));
    await server.getByRole('button', { name: 'Tùy chọn của Ghi chú' }).click();
    await page.getByRole('menuitem', { name: 'Kiểm tra kết nối' }).click();
    await page.getByText('Ghi chú đã kết nối, có 11 công cụ.').waitFor();
    await server.getByRole('switch', { name: 'Bật Ghi chú' }).click();
    await server.getByLabel('Đang tắt').waitFor();
    await server.getByRole('button', { name: 'Tùy chọn của Ghi chú' }).click();
    await page.getByRole('menuitem', { name: 'Xóa' }).click();
    await page.getByText('Chưa nối máy chủ nào.').waitFor();
    await closeSettings();
  });

  await step('Quy trình có sẵn: đủ 100, tìm không dấu, thiếu thông tin thì hỏi, chạy được', async () => {
    const { groups } = await api('/api/daily-playbooks');
    assert.equal(groups.flatMap((g) => g.playbooks).length, 100);
    await openSettings('Quy trình có sẵn');
    await page.getByPlaceholder('Tìm trong 100 quy trình').waitFor();
    await shot('02a-quy-trinh-co-san');
    await page.getByPlaceholder('Tìm trong 100 quy trình').fill('so sanh gia');
    const row = page.getByTestId('daily_price_compare');
    await row.getByRole('button', { name: 'Chạy' }).click();
    await row.getByText('Bạn muốn xem giá sản phẩm nào?').waitFor();
    await shot('02a-quy-trinh-hoi-them');
    await row.locator('input').fill('máy in HP 107w');
    await row.getByRole('button', { name: 'Chạy' }).click();
    await page.locator(NAV).waitFor({ state: 'detached' });
    await page.waitForFunction(() => document.body.innerText.includes('Chạy thẳng quy trình đã lưu: So sánh giá sản phẩm'), null, { timeout: 20000 });
    // Chờ lượt chạy kết thúc trước bước tiếp theo.
    await page.getByTitle('Gửi lệnh').waitFor({ timeout: 20000 });
    await page.waitForTimeout(500);
  });

  await step('Bật Chế độ Key API từ nút trên thanh chat', async () => {
    await openOptions();
    await page.getByTestId('key-mode-chip').click();
    await pageTitle('Chế độ Key API').waitFor();
    const card = page.locator('.set-page');
    await card.getByTestId('key-roles').click();
    const coordSelect = card.getByLabel('Key Điều phối', { exact: true });
    await coordSelect.waitFor();
    await coordSelect.selectOption(keys[0]);
    await page.getByTestId('subagent-2').waitFor();
    await shot('02-key-mode');
    const cfg = await api('/api/config');
    assert.equal(cfg.settings.key_roles_enabled, true);
    assert.equal(cfg.settings.coordinator_key, keys[0]);
    await closeSettings();
    await openOptions();
    assert.ok((await page.getByTestId('key-mode-chip').getAttribute('class')).includes('active'));
    await closePlus();
  });

  await step('Cài 5 Sub-Agent và số lần gọi mỗi phút', async () => {
    const saved = () => page.waitForResponse((r) => r.url().endsWith('/api/settings') && r.request().method() === 'PUT' && r.ok());
    await openSettings('Chế độ Key API');
    for (let i = 1; i <= 5; i += 1) await page.getByTestId(`subagent-${i}`).waitFor();
    const rpm = page.getByLabel('Số lần gọi mỗi phút của Điều phối', { exact: true });
    await rpm.fill('30');
    await Promise.all([saved(), rpm.press('Enter')]);
    await Promise.all([saved(), page.getByLabel('Key của Sub-Agent 1', { exact: true }).selectOption(keys[2])]);
    const rpm1 = page.getByLabel('Số lần gọi mỗi phút của Sub-Agent 1', { exact: true });
    await rpm1.fill('10');
    await Promise.all([saved(), rpm1.press('Enter')]);
    const model = page.getByLabel('Model của Sub-Agent 1', { exact: true });
    await Promise.all([saved(), model.selectOption({ index: 1 })]);
    // Máy chủ đã lưu nhưng giao diện có thể chưa vẽ lại, nên chờ ô chọn hiện đúng model.
    await model.locator('option:checked:not([value=""])').waitFor({ state: 'attached' });
    const picked = await model.inputValue();
    // Key Gemini 2 đã nằm ở ô 1 nên ô 2 tự lấy Gemini 1 và không cho chọn trùng
    await page.getByLabel('Key của Sub-Agent 2', { exact: true }).locator('option:checked', { hasText: 'Gemini 1' }).waitFor({ state: 'attached' });
    assert.equal(await page.getByLabel('Key của Sub-Agent 2', { exact: true }).locator(`option[value="${keys[2]}"]`).count(), 0);
    const { settings } = await api('/api/config');
    assert.equal(settings.coordinator_rpm, 30);
    assert.deepEqual(settings.subagents[0], { key: keys[2], model: picked, rpm: 10 });
    assert.equal(settings.subagents.length, 5);
    await shot('02b-subagent-rpm');
    await closeSettings();
  });

  await step('Chọn cách trả lời "Cẩn trọng" (mức high)', async () => {
    await openSettings('Model');
    await pickChoice('Cách trả lời', 'Cẩn trọng');
    await page.locator('.set-choice .on', { hasText: 'Cẩn trọng' }).waitFor();
    await page.waitForTimeout(300);
    const cfg = await api('/api/config');
    assert.equal(cfg.settings.ai_profile, 'careful');
    await closeSettings();
  });

  await step('Trò chuyện: gửi và nhận trả lời', async () => {
    await setMode('Trò chuyện');
    await sendAndWait('Xin chào từ kiểm thử giao diện');
    await shot('03-chat');
  });

  await step('Trò chuyện + Suy nghĩ', async () => {
    await toggleThinking();
    await sendAndWait('Câu hỏi cần suy nghĩ kỹ');
    await toggleThinking();
  });

  await step('Agent: gửi lệnh và nhận trả lời của Điều phối', async () => {
    await newChat();
    await setMode('Agent');
    await sendAndWait('Agent ơi chào bạn');
    await page.waitForFunction(() => document.body.innerText.includes('Điều phối trả lời'), null, { timeout: 20000 });
    await shot('04-agent');
  });

  await step('Viết Code và Code Web chạy được', async () => {
    await newChat();
    await setMode('Viết Code');
    await sendAndWait('Viết hàm cộng hai số');
    await newChat();
    await setMode('Code Web');
    await sendAndWait('Dựng trang giới thiệu');
  });

  await step('Các cuộc trò chuyện được lưu lại', async () => {
    const sessions = (await api('/api/sessions')).sessions;
    assert.ok(sessions.length >= 3, `chỉ có ${sessions.length} cuộc trò chuyện`);
  });

  await step('Lịch sử: mở, tìm, đổi chủ đề', async () => {
    await openHistory();
    const find = page.getByLabel('Tìm tên phiên hoặc nội dung');
    await find.fill('Agent');
    await page.waitForTimeout(300);
    await find.fill('');
    await shot('05-history');
  });

  await step('Tắt Chế độ Key API', async () => {
    await openSettings('Chế độ Key API');
    await page.getByTestId('key-roles').click();
    await page.waitForTimeout(500);
    assert.equal((await api('/api/config')).settings.key_roles_enabled, false);
    await closeSettings();
  });

  await step('Chuyển ảnh, video hai chiều với điện thoại giả', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'glass-files-'));
    const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');
    writeFileSync(join(dir, 'anh-pc.png'), png);
    await api('/api/mobile/settings', { method: 'PUT', body: JSON.stringify({ receive_dir: dir }) });
    const st = await api('/api/mobile/status');
    const http = `http://127.0.0.1:${st.port}`;
    const headers = { 'X-Glass-Token': st.qr.token };

    // Mở WebSocket trong trang vì Node 20 chưa có sẵn WebSocket.
    await page.evaluate(({ port, token }) => {
      const ws = new WebSocket(`ws://127.0.0.1:${port}/mobile-bridge`);
      window.__phone = ws;
      window.__pushed = new Promise((resolve) => {
        ws.onmessage = (m) => {
          const f = JSON.parse(m.data);
          if (f.type === 'file_push') resolve(f.payload);
        };
      });
      ws.onopen = () => ws.send(JSON.stringify({ type: 'auth_hello', payload: { token, deviceName: 'Pixel E2E' } }));
    }, { port: st.port, token: st.qr.token });

    // Máy vừa nối: hai Lumi nhảy lại gần nhau ở góc, khay cũng biết tên máy.
    await page.getByTestId('lumi-meet').waitFor();
    await page.waitForFunction(() => window.__tray?.lan.startsWith('Pixel E2E'));
    await page.waitForTimeout(4200);
    await shot('lan-meet');
    await page.getByTestId('lumi-meet').getByRole('button').click();

    await openSettings('Thiết bị');
    const card = page.getByTestId('mobile-files');
    await page.evaluate((d) => { window.__e2eDir = d; }, dir);
    await page.waitForFunction(() => document.body.innerText.includes('Pixel E2E'), null, { timeout: 10000 });
    await page.getByTestId('lan-scene').getByRole('img', { name: 'Đã kết nối: PC này, Pixel E2E' }).waitFor();

    await card.locator('input[type=file]').setInputFiles(join(dir, 'anh-pc.png'));
    const push = await page.evaluate(() => window.__pushed);
    const got = Buffer.from(await (await fetch(http + push.url, { headers })).arrayBuffer());
    assert.ok(got.equals(png), 'ảnh tải về điện thoại khác ảnh gốc');
    await fetch(`${http}/files/status/${push.id}`, { method: 'POST', headers, body: JSON.stringify({ state: 'done' }) });
    await card.getByText('Đã gửi tới Pixel E2E').first().waitFor();

    const video = Buffer.alloc(3_000_000, 7);
    const up = await fetch(`${http}/files/upload?name=${encodeURIComponent('Kỳ nghỉ.mp4')}&size=${video.length}`, { method: 'POST', headers, body: video });
    assert.equal(up.status, 200);
    await card.getByText('Kỳ nghỉ.mp4').first().waitFor();
    await card.getByText('Đã nhận từ').first().waitFor();
    assert.ok(readFileSync(join(dir, 'Kỳ nghỉ.mp4')).equals(video));
    await card.scrollIntoViewIfNeeded();
    await shot('06-chuyen-anh-video');
    await page.evaluate(() => window.__phone.close());
    await closeSettings();
  });

  await step('Nối chéo: iPhone và Android giả ra lệnh cho nhau và cho PC', async () => {
    const st = await api('/api/mobile/status');
    assert.ok(st.qr.tlsPort && st.qr.fp, 'mã QR thiếu thông tin kết nối mã hóa');
    await page.evaluate(({ port, token }) => {
      window.__peers = {};
      const join = (name, platform, caps) => new Promise((resolve) => {
        const ws = new WebSocket(`ws://127.0.0.1:${port}/mobile-bridge`);
        const me = { ws, frames: [], send: (o) => ws.send(JSON.stringify(o)) };
        ws.onmessage = (m) => {
          const f = JSON.parse(m.data);
          me.frames.push(f);
          if (f.type === 'auth_ok') { me.id = f.payload.deviceId; resolve(); }
          if (f.type === 'agent_dispatch') me.send({ type: 'cmd_status', to: f.from, payload: { cmdId: f.payload.cmdId, state: 'done', message: `${name} đã làm xong` } });
        };
        ws.onopen = () => me.send({ type: 'auth_hello', payload: { token, proto: 2, deviceKey: `e2e-${name}`, platform, deviceName: name, caps } });
        window.__peers[platform] = me;
      });
      return Promise.all([join('iPhone E2E', 'ios', ['agent', 'files']), join('Android E2E', 'android', ['agent', 'skills', 'files'])]);
    }, { port: st.port, token: st.qr.token });
    const status = (id) => page.waitForFunction(
      (c) => window.__peers.ios.frames.find((f) => f.type === 'cmd_status' && f.payload.cmdId === c && ['done', 'error', 'rejected'].includes(f.payload.state))?.payload,
      id, { timeout: 30000 },
    ).then((h) => h.jsonValue());
    await page.evaluate(() => {
      const { ios, android } = window.__peers;
      ios.send({ type: 'agent_dispatch', to: android.id, payload: { cmdId: 'sang-android', prompt: 'mở YouTube' } });
      ios.send({ type: 'agent_dispatch', to: 'pc', payload: { cmdId: 'sang-pc', prompt: 'Chào PC' } });
    });
    assert.equal((await status('sang-android')).message, 'Android E2E đã làm xong');
    const fromPc = await status('sang-pc');
    assert.equal(fromPc.state, 'done', JSON.stringify(fromPc));
    assert.ok(fromPc.message.includes('Chào PC'), fromPc.message);

    await openSettings('Thiết bị');
    const card = page.getByTestId('remote-command');
    await card.getByLabel('Chọn máy nhận').selectOption({ label: 'Android E2E' });
    await card.getByLabel('Việc cần làm').fill('mở Zalo');
    await card.getByRole('button', { name: 'Gửi lệnh' }).click();
    await card.getByText('Android E2E đã làm xong').waitFor();
    assert.equal(await card.getByTestId('mobile-run').count(), 1, 'iPhone không được nhận lệnh gửi riêng cho Android');
    await card.scrollIntoViewIfNeeded();
    await shot('07-noi-cheo');
    await page.evaluate(() => Object.values(window.__peers).forEach((p) => p.ws.close()));
    await closeSettings();
  });

  await step('Đổi đủ 3 màu và 5 video nền, tải lại vẫn giữ; không còn cách quay về giao diện cổ điển', async () => {
    const stage = page.locator('.stage.theme-pack-lumi');
    const settings = async () => (await api('/api/config')).settings;
    await openSettings('Giao diện');
    for (const gone of ['Bộ giao diện', 'Cổ điển', 'Studio 5 chế độ', 'Chất liệu kính']) {
      assert.equal(await page.locator('.set-page').getByText(gone, { exact: true }).count(), 0, `${gone} phải được gỡ`);
    }
    for (const [name, look] of [['Tối', 'dark'], ['Sáng', 'light'], ['Kính lỏng', 'liquid']]) {
      await pickChoice('Màu', name);
      await page.locator(`.stage.lumi-${look}`).waitFor();
    }
    const videos = page.locator('.set-walls button', { hasText: 'Video' });
    assert.equal(await videos.count(), 5);
    const seen = new Set();
    for (let i = 0; i < 5; i += 1) {
      const before = await page.locator('.lumi-backdrop video').count() ? await page.locator('.lumi-backdrop video').getAttribute('src') : '';
      await videos.nth(i).click();
      await page.waitForFunction((was) => { const v = document.querySelector('.lumi-backdrop video'); return v && v.getAttribute('src') !== was; }, before);
      seen.add(await page.locator('.lumi-backdrop video').getAttribute('src'));
    }
    assert.equal(seen.size, 5, 'mỗi hình nền video có địa chỉ riêng');
    await page.getByRole('button', { name: 'Hoàng hôn', exact: true }).click();
    await page.locator('.stage.lumi-liquid.lumi-wp-dark').waitFor();
    await closeSettings();
    await shot('08-lumi-kinh-long');

    // Bản điện thoại hay bản sao lưu cũ có gửi giao diện cũ thì PC vẫn là Lumi.
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ theme_pack: 'classic' }) });
    assert.equal((await settings()).theme_pack, 'lumi');
    await page.reload();
    await page.locator('.stage.lumi-liquid.lumi-wp-dark').waitFor();
    assert.equal(await stage.count(), 1);
    await newChat();
    await setMode('Trò chuyện');
    await sendAndWait('Xin chào sau khi đổi màu');

    await openSettings('Giao diện');
    await pickChoice('Màu', 'Sáng');
    await page.getByRole('button', { name: 'Trắng', exact: true }).first().click();
    await page.locator('.stage.lumi-light.lumi-wp-light').waitFor();
    await closeSettings();
  });

  await step('Hết lượt, sai key: Lumi báo dễ hiểu, giữ cuộc trò chuyện, xử lý xong thì trả lời tiếp', async () => {
    const card = page.getByTestId('problem-card');
    const only = (patch) => api('/api/settings', { method: 'PUT', body: JSON.stringify({ auto_rotate_until_done: false, ...patch }) });
    const ask = async (text) => {
      await page.locator('textarea').first().fill(text);
      await page.getByTitle('Gửi lệnh').click();
      await card.waitFor();
      assert.ok(!/[{}]|invalid_api_key|Rate limit/.test(await card.innerText()), 'không được lộ lỗi thô');
    };
    const answered = (n) => page.waitForFunction((was) => document.body.innerText.split('[giả lập').length - 1 > was, n);
    await newChat();
    await setMode('Trò chuyện');

    await only();
    let before = await countReplies();
    await ask('Kể tên ba loại trà #het-luot');
    await card.getByText(/^02:1[34]:\d\d$/).waitFor();
    await page.waitForTimeout(400);
    await shot('10-het-luot');
    await card.getByRole('button', { name: 'Để sau' }).click();
    await page.getByTestId('problem-strip').getByRole('button', { name: 'Xử lý ngay' }).click();
    await card.getByRole('button', { name: 'Chuyển sang Gemini' }).click();
    await answered(before);
    await card.waitFor({ state: 'detached' });

    await newChat(); // lịch sử của cuộc trước còn chữ #het-luot
    await only();
    before = await countReplies();
    await ask('Kể tên ba loại bánh #sai-key');
    await card.getByLabel('API Key mới').fill('sai');
    await card.getByRole('button', { name: 'Dùng key này' }).click();
    await card.getByText('Key này chưa dùng được').waitFor();
    await shot('11-sai-key');
    await card.getByLabel('Hãng của key').selectOption('groq');
    await card.getByLabel('API Key mới').fill('gsk_e2e_moi');
    await card.getByRole('button', { name: 'Dùng key này' }).click();
    await answered(before);
    await card.waitFor({ state: 'detached' });
    await page.getByTitle('Gửi lệnh').waitFor(); // xong rồi thì nút Dừng phải trở lại nút Gửi
    assert.equal((await api('/api/config')).settings.auto_rotate_until_done, true);
  });

  await step('Hai phiên cùng chạy: danh sách báo từng phiên, xong thì báo, xóa thì hoàn tác được', async () => {
    const send = async (text) => {
      await page.locator('textarea').first().fill(text);
      await page.getByTitle('Gửi lệnh').click();
    };
    const row = (name) => page.locator('.left-sidebar:not(.collapsed) .sb-item', { hasText: name });
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ auto_minimize_to_pill: false }) });
    await newChat();
    await setMode('Agent');
    await send('Việc máy tính #cham');
    await row('Việc máy tính').locator('.sb-run.live').waitFor();
    await newChat();
    await setMode('Agent');
    await send('Việc máy tính thứ hai');
    await page.getByText('Agent đang điều khiển máy tính cho một việc khác').waitFor(); // chuột chỉ có một
    await setMode('Trò chuyện');
    await send('Trò chuyện song song');
    await page.getByText(/giả lập.*Trò chuyện song song/).waitFor({ timeout: 3500 });
    assert.equal(await row('Việc máy tính').locator('.sb-run.live').count(), 1, 'việc máy tính vẫn đang chạy');
    await shot('12-hai-phien');
    await page.getByText(/^Đã xong: “Việc máy tính/).waitFor({ timeout: 15000 });
    const filters = page.getByRole('group', { name: 'Lọc theo chế độ' });
    assert.equal(await filters.count(), 0, 'chưa tìm thì không có hàng nút lọc');
    await page.getByLabel('Tìm tên phiên hoặc nội dung').click();
    await filters.getByRole('button', { name: 'Agent', exact: true }).click();
    assert.equal(await row('Trò chuyện song song').count(), 0);
    await row('Việc máy tính').click();
    await page.getByText('Điều phối trả lời: Việc máy tính').first().waitFor();
    assert.equal(await row('Việc máy tính').locator('.sb-run').count(), 0, 'mở ra xem rồi thì bỏ dòng báo xong');

    const saved = async () => (await api('/api/sessions')).sessions.some((s) => s.title.startsWith('Việc máy tính'));
    const remove = async () => {
      await row('Việc máy tính').hover();
      await row('Việc máy tính').getByTitle('Xóa cuộc trò chuyện').click();
      await row('Việc máy tính').waitFor({ state: 'detached' });
    };
    await remove();
    await page.getByRole('button', { name: 'Hoàn tác' }).click();
    await row('Việc máy tính').waitFor();
    assert.ok(await saved(), 'hoàn tác thì phiên còn nguyên');
    await remove();
    await page.getByRole('button', { name: 'Hoàn tác' }).waitFor({ state: 'detached', timeout: 8000 });
    assert.equal(await saved(), false);
    await filters.getByRole('button', { name: 'Tất cả' }).click();
  });

  await step('Nhật ký Agent: xem từng bước, duyệt ngay trong nhật ký, lọc và xuất tệp', async () => {
    await newChat();
    await setMode('Agent');
    await page.locator('textarea').first().fill('Quét thư mục #buoc');
    await page.getByTitle('Gửi lệnh').click();
    await page.getByRole('button', { name: 'Nhật ký Agent' }).click();
    const panel = page.getByRole('dialog', { name: 'Nhật ký Agent' });
    await panel.getByText('Đang tạm dừng tại bước 2 (Chờ bạn duyệt)').waitFor();
    await panel.getByRole('button', { name: 'Cho phép' }).click();
    await panel.getByText('Lượt chạy đã xong').waitFor();
    await panel.getByRole('button', { name: 'Tầng Cam (1)' }).click();
    const row = panel.locator('.lumi-log-step');
    assert.equal(await row.count(), 1);
    await row.getByRole('button').click();
    await row.getByText('Đường dẫn').waitFor();
    await shot('13-nhat-ky');
    const [file] = await Promise.all([page.waitForEvent('download'), panel.getByRole('button', { name: 'Xuất .JSON' }).click()]);
    const saved = JSON.parse(readFileSync(await file.path(), 'utf8'));
    assert.deepEqual(saved.entries.map((e) => e.kind), ['run', 'step', 'step', 'end']);
    await page.keyboard.press('Escape');
    await panel.waitFor({ state: 'detached' });
  });

  await step('Mini-Bar Lumi: cửa sổ co theo nội dung, xin duyệt, thu về ORB, xem lại nhật ký trong Cài đặt', async () => {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ auto_minimize_to_pill: true }) });
    await page.evaluate(() => { window.glassElectron.resizePill = (h, w) => { window.__pill = [w, h]; }; });
    const size = () => page.evaluate(() => window.__pill);
    await newChat();
    await setMode('Agent');
    await page.locator('textarea').first().fill('Dọn thư mục #buoc');
    await page.getByTitle('Gửi lệnh').click();
    const mini = page.getByTestId('lumi-mini');
    const allow = mini.getByRole('button', { name: 'Cho phép', exact: true });
    await allow.waitFor();
    await page.waitForTimeout(400);
    const asking = await size();
    await shot('14-mini-xin-duyet');
    await mini.getByRole('button', { name: 'Nét mặt Lumi' }).click();
    assert.match(await mini.locator('.lumi-mini-ring button').innerText(), /^\d\d:\d\d$/);
    await mini.getByRole('button', { name: 'Nét mặt Lumi' }).click();
    await allow.click();
    await mini.locator('.lumi-mini-step').waitFor();
    await page.waitForTimeout(350);
    await shot('14-mini-dang-chay');
    await mini.waitFor({ state: 'detached', timeout: 15000 });

    // Thu nhỏ bằng tay khi không có việc: thẻ thấp hơn, ORB nhỏ hẳn.
    await openSettings('An toàn');
    await page.getByRole('button', { name: 'Thu gọn ngay' }).click();
    await mini.waitFor();
    await page.waitForTimeout(300);
    const idle = await size();
    await shot('15-mini-ranh');
    assert.ok(idle[1] < asking[1], `không còn câu hỏi thì thẻ thấp lại: ${idle} so với ${asking}`);
    await mini.getByRole('button', { name: 'Thu nhỏ còn Lumi' }).click();
    await page.waitForTimeout(400);
    const orb = await size();
    assert.ok(orb[0] <= 140 && orb[1] <= 160, `ORB ${orb}`);
    await shot('15-orb');
    await mini.getByRole('button', { name: 'Mở thẻ chi tiết' }).click();
    await mini.getByRole('button', { name: 'Mở lại cửa sổ GlassAgent' }).click();
    await mini.waitFor({ state: 'detached' });
    await page.waitForTimeout(900);

    // Phím gọi Lumi: con trỏ nằm sẵn trong ô hỏi, câu trả lời hiện ngay trong thẻ, bấm lần nữa thì về cửa sổ cũ.
    await page.evaluate(() => window.__summon({ open: true }));
    const ask = mini.getByLabel('Nhờ Lumi');
    await ask.waitFor();
    assert.ok(await ask.evaluate((el) => el === document.activeElement), 'con trỏ nằm sẵn trong ô hỏi');
    await ask.fill('12 cộng 30 bằng mấy');
    await ask.press('Enter');
    await mini.getByTestId('mini-reply').getByText('42').first().waitFor();
    await shot('16-mini-hoi-nhanh');
    await page.evaluate(() => window.__summon({ open: false }));
    await mini.waitFor({ state: 'detached' });

    await page.waitForTimeout(900);
    await openSettings('Nhật ký');
    await shot('16-viec-da-chay');
    await page.getByTestId('log-list').getByRole('button', { name: 'Dọn thư mục' }).click();
    await page.getByRole('dialog', { name: 'Nhật ký Agent' }).getByText('Lượt chạy đã xong').waitFor();
    await page.keyboard.press('Escape');
  });

  await step('Tầng Đỏ khóa cứng, làm tay xong thì chạy tiếp; công tắc Smart Stop được lưu', async () => {
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ auto_minimize_to_pill: false }) });
    await page.waitForTimeout(700);
    await newChat();
    await setMode('Agent');
    await page.locator('textarea').first().fill('Trả tiền đơn hàng #khoa-do');
    await page.getByTitle('Gửi lệnh').click();
    const dock = page.locator('.lumi-dock.held');
    await dock.getByText('Lumi không tự làm bước này').waitFor();
    await page.waitForTimeout(500);
    await shot('17-khoa-do');
    await page.getByTitle('Thu nhỏ sang thanh Mini-Bar nổi').click();
    const guard = page.getByTestId('lumi-guard');
    await guard.waitFor();
    await page.waitForTimeout(500);
    await shot('18-mini-khoa-do');
    await guard.getByRole('button', { name: 'Tiếp tục' }).click();
    await page.getByTestId('lumi-mini').waitFor({ state: 'detached', timeout: 15000 });
    await page.getByText('Bạn đã nhập thẻ, mình làm nốt').first().waitFor();

    await page.waitForTimeout(900);
    await openSettings('An toàn');
    await page.getByTestId('smart-stop').getByLabel('Đủ số bước').click(); // công tắc đổi sau khi backend lưu xong
    await page.waitForTimeout(400);
    await shot('19-an-toan');
    assert.equal((await api('/api/config')).settings.smart_stop_target, true);
    const orange = page.getByTestId('orange-ask');
    assert.equal(await orange.isChecked(), true);
    await orange.click();
    await page.waitForTimeout(400);
    assert.equal((await api('/api/config')).settings.orange_ask, false);
    await orange.click();
    await page.waitForTimeout(400);
    await page.keyboard.press('Escape');
  });

  await step('Giữ nút gửi để nói: lời nói vào ô nhập, chưa tự gửi', async () => {
    await newChat();
    const box = page.locator('textarea').first();
    await box.fill('');
    await page.getByTestId('lumi-send').hover();
    await page.mouse.down();
    await page.locator('.send-btn.listening').waitFor();
    await page.waitForTimeout(1200);
    await shot('20-dang-nghe');
    await page.mouse.up();
    await page.waitForFunction(() => document.querySelector('textarea').value === 'Mở lịch hôm nay');
    assert.equal(await page.locator('.send-btn.stopping').count(), 0);

    await box.fill('');
    await page.keyboard.down('Control');
    await page.keyboard.down('Space');
    await page.locator('.send-btn.listening').waitFor();
    await page.waitForTimeout(1200);
    await page.keyboard.up('Space');
    await page.keyboard.up('Control');
    await page.waitForFunction(() => document.querySelector('textarea').value === 'Mở lịch hôm nay');

    // Bắt đầu trò chuyện: Lumi giữa màn hình bay vào vòng quanh nút gửi chứ không biến mất rồi hiện lại.
    const flight = page.evaluate(() => new Promise((resolve) => {
      const path = [];
      const t0 = performance.now();
      const look = () => {
        const r = document.querySelector('[data-testid=lumi-fly]')?.getBoundingClientRect();
        if (r) path.push([r.top + r.height / 2, r.width]);
        if ((!r && path.length) || performance.now() - t0 > 4000) resolve(path); else requestAnimationFrame(look);
      };
      look();
    }));
    await page.getByTitle('Gửi lệnh').click();
    const path = await flight;
    assert.ok(path.length > 3, `Lumi không bay: ${path.length} khung hình`);
    assert.ok(path[0][1] > 140 && path.at(-1)[1] < 60 && path.at(-1)[0] > path[0][0], JSON.stringify([path[0], path.at(-1)]));
    await page.getByText('Mở lịch hôm nay').first().waitFor();
  });

  await step('Agent chạy không giới hạn thời gian: đồng hồ hiện vô cực', async () => {
    await newChat();
    await setMode('Agent');
    await openOptions();
    const limit = page.getByTitle('Đổi giới hạn thời gian');
    for (let i = 0; i < 6 && !(await limit.getByText('Không giới hạn', { exact: true }).count()); i += 1) {
      await limit.click();
      await page.waitForTimeout(200);
    }
    await page.keyboard.press('Escape');
    const chip = page.getByTitle('Agent chạy tới khi xong việc, bấm để đổi');
    await chip.getByText('Không giới hạn', { exact: true }).waitFor();
    assert.equal((await api('/api/config')).settings.default_time_limit_sec, 0);
    await chip.click();
    await chip.waitFor({ state: 'detached' }); // về mức mặc định 5 phút thì ô nhập không còn nhãn
    await openOptions();
    await limit.getByText('5 phút', { exact: true }).waitFor();
    await page.keyboard.press('Escape');
  });

  await step('Việc làm tại máy: gợi ý bấm là chạy, 0 token, hẹn giờ đếm ngược rồi bỏ được', async () => {
    await page.getByTitle('Cuộc trò chuyện mới').first().click();
    const chips = page.getByTestId('lumi-chips').getByRole('button');
    assert.equal(await chips.count(), 0, 'chưa chạm ô nhập thì không có gợi ý');
    await page.locator('.ph-input').click();
    assert.equal(await chips.count(), 4);
    await shot('goi-y-tai-may');
    await page.locator('.ph-input').fill('hẹn giờ 10 phút');
    await page.keyboard.press('Enter');
    const answer = page.locator('.msg.assistant').last();
    await answer.getByText('Đã hẹn 10 phút.').waitFor();
    assert.match(await answer.locator('.agent-meta').innerText(), /Cục bộ[\s\S]*0 token/i);
    await page.getByTestId('lumi-timers').getByText(/09:5\d|10:00/).waitFor();
    await shot('hen-gio');
    await page.getByRole('button', { name: 'Bỏ Hẹn giờ' }).click();
    await page.getByTestId('lumi-timers').waitFor({ state: 'detached' });
    await page.locator('.lumi-log-open').click();
    await page.getByText('Hẹn giờ và Pomodoro · Cục bộ · 0 token').waitFor();
    await page.keyboard.press('Escape');
    await page.getByTitle('Cuộc trò chuyện mới').first().click();
    await page.locator('.ph-input').click();
    await page.getByTestId('lumi-chips').getByRole('button').last().click();
    await page.locator('.msg.assistant').getByText(/Ổ đĩa hệ thống còn trống/).waitFor();
  });

  await step('Việc Tầng Cam tại máy: hỏi trước, từ chối thì không làm gì', async () => {
    await page.getByTitle('Cuộc trò chuyện mới').first().click();
    await page.locator('.ph-input').fill('gom gọn thư mục tải xuống');
    await page.keyboard.press('Enter');
    const bar = page.getByTestId('lumi-ask');
    await bar.getByText(/Chuyển 1 tệp ở thư mục Tải xuống/).waitFor();
    assert.equal(await bar.getByRole('button', { name: 'Luôn phép' }).count(), 0);
    await page.waitForTimeout(400);
    await shot('hoi-duyet-tai-may');
    await bar.getByRole('button', { name: 'Từ chối' }).click();
    await page.locator('.msg.assistant').getByText(/chưa làm gì cả/).waitFor();
    await bar.waitFor({ state: 'detached' });
  });

  await step('Tác vụ 101 đến 200: thở, bài tập, đồng hồ, tiếng mưa, việc chạy nền, bong bóng nổi', async () => {
    const say = async (text) => { await page.locator('.ph-input').fill(text); await page.keyboard.press('Enter'); };
    const calm = page.getByTestId('lumi-calm');
    await page.getByTitle('Cuộc trò chuyện mới').first().click();
    await say('thở thư giãn');
    await calm.getByText('Hít vào').waitFor();
    await calm.getByText('Giữ hơi').waitFor();
    await shot('tho-thu-gian');
    await page.keyboard.press('Escape');
    await calm.waitFor({ state: 'detached' });
    await say('tập 30 giây nghỉ 15 giây 8 hiệp');
    await calm.getByText('Hiệp 1 trên 8').waitFor();
    await calm.getByText('Tập', { exact: true }).waitFor();
    await shot('bai-tap');
    await calm.getByRole('button', { name: 'Đóng' }).click();
    await say('mở đồng hồ toàn màn hình');
    await calm.locator('time').waitFor();
    await shot('dong-ho');
    await calm.getByRole('button', { name: 'Đóng' }).click();
    await calm.waitFor({ state: 'detached' });
    await say('phát tiếng mưa');
    const strip = page.getByTestId('lumi-timers');
    await strip.getByText('Tiếng mưa').waitFor();
    await strip.getByRole('button', { name: 'Tắt Tiếng mưa' }).click();
    await strip.waitFor({ state: 'detached' });
    await say('tính mã sha256 của tệp vừa tải');
    await page.locator('.msg.assistant').last().getByText(/SHA-256/i).waitFor();
    assert.equal(await page.locator('.msg.assistant .streaming, .stop-btn').count(), 0);
    await say('chuyển sang bong bóng nổi');
    await page.locator('.lumi-mini.orb').waitFor();
    await page.getByRole('button', { name: 'Mở thẻ chi tiết' }).click();
    await page.locator('.lumi-mini:not(.orb)').waitFor();
    await page.getByRole('button', { name: 'Mở lại cửa sổ GlassAgent' }).click();
    await page.locator('.ph-input').waitFor();
  });

  await step('Tác vụ 351 đến 500: giãn cơ, đếm nhịp, che màn hình, phiên tạm, ảnh Lumi, khóa Windows Hello', async () => {
    const say = async (text) => { await page.locator('.ph-input').fill(text); await page.keyboard.press('Enter'); };
    const calm = page.getByTestId('lumi-calm');
    await page.getByTitle('Cuộc trò chuyện mới').first().click();
    await say('tập giãn cổ và vai');
    await calm.getByText('Động tác 1 trên 8').waitFor();
    await shot('gian-co');
    await page.keyboard.press('Escape');
    await calm.waitFor({ state: 'detached' });
    await say('bật máy đếm nhịp 90');
    const strip = page.getByTestId('lumi-timers');
    await strip.getByText('Máy đếm nhịp').waitFor();
    await strip.getByRole('button', { name: 'Tắt máy đếm nhịp' }).click();
    await strip.waitFor({ state: 'detached' });

    const veil = page.getByTestId('lumi-veil');
    await say('che mờ GlassAgent');
    await veil.waitFor();
    await shot('che-man-hinh');
    await page.keyboard.press('Control+Shift+H');
    await veil.waitFor({ state: 'detached' });

    await say('bật phiên tạm');
    await page.locator('.msg').first().waitFor({ state: 'detached' });
    await say('xuất ảnh lumi nét cao');
    await page.getByText(/Đã lưu ảnh Lumi: .*Lumi 1000\.png/).waitFor();
    await say('tắt phiên tạm');
    await page.locator('.msg').first().waitFor({ state: 'detached' });
    await page.getByText('Phiên tạm', { exact: true }).waitFor({ state: 'detached' });

    await say('nghe thử hiệu ứng âm thanh');
    await page.getByTestId('lumi-sound').getByText('Nhạc theo tác vụ').waitFor();
    await page.keyboard.press('Escape');
    const yes = () => page.getByTestId('lumi-ask').getByRole('button', { name: 'Chạy ngay' }).click();
    await say('khóa GlassAgent bằng vân tay');
    await yes();
    await page.locator('.msg.assistant').getByText(/Từ lần mở app sau/).waitFor();
    await page.reload();
    const lock = page.getByTestId('lumi-lock');
    await lock.getByText(/chưa xác nhận được bạn/).waitFor();
    await shot('khoa-app');
    await lock.getByRole('button', { name: 'Mở khóa' }).click();
    await lock.waitFor({ state: 'detached' });
    await page.locator('.ph-input').waitFor();
    await say('tắt khóa ứng dụng');
    await yes();
    await page.locator('.msg.assistant').getByText('Đã bỏ khóa GlassAgent.').waitFor();
  });

  await step('Lumi hỏi lại câu dễ nhầm: chọn lệnh gần nghĩa, hủy, và ba chế độ trong Cài đặt', async () => {
    const say = async (text) => { await page.locator('.ph-input').fill(text); await page.keyboard.press('Enter'); };
    const ask = page.getByTestId('lumi-ask');
    await page.getByTitle('Cuộc trò chuyện mới').first().click();
    await say('hẹn giờ');
    await ask.getByText('Ý bạn là hẹn giờ 5 phút phải không?').waitFor();
    assert.deepEqual(await ask.getByRole('button').allInnerTexts(), ['Chạy ngay', 'Ý khác', 'Hủy']);
    await ask.getByRole('button', { name: 'Ý khác' }).click();
    assert.deepEqual(await ask.getByRole('button').allInnerTexts(), ['Chạy ngay', 'Hẹn giờ 10 phút', 'Hẹn giờ 30 phút', 'Để AI xử lý', 'Hủy']);
    await shot('lumi-hoi-lai');
    await ask.getByRole('button', { name: 'Hẹn giờ 30 phút' }).click();
    const strip = page.getByTestId('lumi-timers');
    await strip.getByText(/29:/).waitFor();
    await say('dừng hẹn giờ');
    await ask.getByRole('button', { name: 'Hủy' }).click();
    await page.locator('.msg.assistant').getByText('Mình dừng ở đây, chưa làm gì cả.').waitFor();
    await strip.getByText(/29:/).waitFor();
    await openSettings('An toàn');
    const pick = page.getByTestId('local-confirm');
    assert.equal(await pick.getByRole('radio', { name: 'Khi dễ nhầm' }).isChecked(), true);
    await pick.getByText('Chỉ việc Tầng Cam').click();
    await pick.scrollIntoViewIfNeeded();
    await shot('ba-che-do-hoi-lai');
    await page.keyboard.press('Escape');
    await say('dừng hẹn giờ');
    await strip.waitFor({ state: 'detached' });
    assert.equal(await ask.count(), 0);
  });

  await step('Lumi nhớ thói quen: nói lại là chạy luôn, xóa, hoàn tác và xóa hết trong Lumi đã học', async () => {
    const strip = page.getByTestId('lumi-timers');
    await api('/api/settings', { method: 'PUT', body: JSON.stringify({ local_confirm: 'auto' }) });
    await page.locator('.ph-input').fill('Hẹn  giờ!');
    await page.keyboard.press('Enter');
    await strip.getByText(/29:/).waitFor();
    assert.equal(await page.getByTestId('lumi-ask').count(), 0, 'đã học rồi thì không hỏi nữa');
    await openSettings('Lumi đã học');
    const habits = page.getByTestId('lumi-habits');
    const row = habits.getByRole('group', { name: 'hẹn giờ' });
    await row.getByText('Hẹn giờ 30 phút').waitFor();
    await row.getByText('2 lần').waitFor();
    await habits.scrollIntoViewIfNeeded();
    await shot('thoi-quen');
    await habits.getByRole('button', { name: 'Xóa thói quen hẹn giờ' }).click();
    await row.waitFor({ state: 'detached' });
    await habits.getByRole('button', { name: 'Hoàn tác' }).click();
    await row.getByText('2 lần').waitFor();
    await habits.getByRole('button', { name: 'Xóa tất cả' }).click();
    await habits.getByRole('button', { name: 'Xóa hết' }).click();
    await habits.getByText('Chưa có câu nào.').waitFor();
    assert.deepEqual((await api('/api/habits')).habits, []);
    await closeSettings();
  });

  await step('Kĩ Năng: làm xong thì hỏi lưu, lần sau chạy không tốn AI, sửa câu gọi, tắt, xóa và hoàn tác', async () => {
    const send = async (text) => { await newChat(); await setMode('Agent'); await page.locator('textarea').first().fill(text); await page.getByTitle('Gửi lệnh').click(); };
    await send('Tìm tai nghe trên shop rồi lọc giá #trang-mau');
    for (const what of ['Nhập vào', 'Bấm']) await page.getByTestId('lumi-ask').filter({ hasText: what }).getByRole('button', { name: 'Cho phép', exact: true }).click(); // chế độ hỏi từng bước
    const offer = page.getByTestId('skill-offer');
    await offer.getByText('Lưu 3 bước này thành Kĩ Năng?').waitFor({ timeout: 20000 });
    await shot('30-de-nghi-luu');
    await offer.getByRole('button', { name: 'Lưu', exact: true }).click();
    await page.getByText('Đã lưu Kĩ Năng').waitFor();
    await openSettings('Lumi đã học');
    const list = page.getByTestId('lumi-skills');
    const pick = async (name) => { await list.getByRole('button', { name: /^Tùy chọn của/ }).click(); await page.getByRole('menuitem', { name, exact: true }).click(); };
    await pick('Sửa câu gọi');
    const phrase = list.getByLabel('Câu gọi');
    assert.equal(await phrase.inputValue(), 'Tìm {{từ khóa}} trên shop rồi lọc giá #trang-mau');
    await phrase.fill('Tìm {{từ khóa}} ở shop quen');
    await shot('31-sua-cau-goi');
    await list.getByRole('button', { name: 'Lưu câu gọi' }).click();
    await list.getByText('0 lần').waitFor();
    await closeSettings();
    await send('Lumi ơi tìm loa kéo ở shop quen giúp mình');
    await page.getByText('chạy bằng Kĩ Năng đã học').waitFor({ timeout: 20000 });
    await page.getByText('0 token').first().waitFor();
    await shot('32-chay-lai');
    await openSettings('Lumi đã học');
    await list.getByText('1 lần').waitFor();
    await list.getByText(/^Đỡ tốn [\d.]+ token$/).waitFor();
    await shot('33-ky-nang');
    await pick('Tắt');
    await list.getByText('Đang tắt').waitFor();
    await pick('Xóa');
    await list.getByText('Chưa có Kĩ Năng nào.').waitFor();
    await list.getByRole('button', { name: 'Hoàn tác' }).click();
    await list.getByText('Đang tắt').waitFor();
    await closeSettings();
  });

  await step('Trung tâm Hướng dẫn: đủ 8 mục, nút đi tắt mở đúng trang, chạy lại hướng dẫn từng bước', async () => {
    // Mục, nút đi tắt, và trang phải được mở.
    await openSettings('Hướng dẫn');
    const topics = page.getByTestId('lumi-guide').getByRole('button');
    assert.equal(await topics.count(), 8);
    for (const [i, link, title] of [[0, 'Mở Giao diện', 'Giao diện'], [1, 'Xem câu Lumi đã học', 'Lumi đã học'], [3, 'Mở Kĩ Năng', 'Kĩ Năng'], [4, 'Mở phần An toàn', 'An toàn'], [5, 'Mở Thiết bị', 'Thiết bị'], [7, 'Gửi báo lỗi', 'Báo lỗi']]) {
      await page.locator(NAV).getByRole('button', { name: 'Hướng dẫn' }).click();
      await topics.nth(i).click();
      await page.locator('.lumi-guide').getByRole('button', { name: link }).click();
      await pageTitle(title).waitFor();
      await page.locator(`${NAV} [aria-current=page]`).filter({ hasText: title }).waitFor();
    }
    await page.locator(NAV).getByRole('button', { name: 'Hướng dẫn' }).click();
    await page.getByRole('button', { name: 'Xem lại hướng dẫn từng bước' }).click();
    await page.getByTestId('lumi-tour').getByText('1/8', { exact: true }).waitFor();
    assert.equal(await page.locator(NAV).count(), 0);
    await page.keyboard.press('Escape');
    await page.getByTestId('lumi-tour').waitFor({ state: 'detached' });
  });

  await step('Báo lỗi: nối kho riêng tư, gửi kèm ảnh, hiện trong danh sách đã gửi', async () => {
    const token = 'github_pat_' + 'a'.repeat(40);
    await openSettings('Báo lỗi');
    const card = page.getByTestId('bug-card');
    await card.getByLabel('Mô tả vấn đề').fill('Nút gửi bị lệch khi thu nhỏ cửa sổ');
    await page.getByTestId('bug-files').setInputFiles({ name: 'lỗi.png', mimeType: 'image/png', buffer: await page.screenshot() });
    await card.getByAltText('lỗi.png').waitFor();
    await shot('bao-loi');
    await card.getByRole('button', { name: 'Gửi', exact: true }).click();
    await page.getByRole('alert').getByText(/chưa gửi được/).waitFor(); // chưa nối kho thì nằm lại trên máy
    const connect = page.getByTestId('bug-connect');
    await connect.getByRole('button', { name: 'Nối kho góp ý, làm một lần' }).click();
    await connect.getByLabel('Mã truy cập GitHub').fill('sai-ma-truy-cap-hoan-toan');
    await connect.getByRole('button', { name: 'Kiểm tra và lưu' }).click();
    await connect.getByText(/sai hoặc đã hết hạn/).waitFor();
    await connect.getByLabel('Mã truy cập GitHub').fill(token);
    await connect.getByRole('button', { name: 'Kiểm tra và lưu' }).click();
    await page.getByTestId('bug-list').getByText('Đã gửi', { exact: true }).waitFor(); // tự gửi báo lỗi đang chờ
    await shot('bao-loi-da-gui');
    assert.ok(!(await page.content()).includes(token));
    await page.keyboard.press('Escape');
  });

  await step('Không có lỗi JavaScript trong suốt phiên', async () => {
    assert.deepEqual(pageErrors, []);
  });
} finally {
  console.log(results.join('\n'));
  if (pageErrors.length) console.log('Lỗi trang:\n' + pageErrors.join('\n'));
  await browser.close();
}
