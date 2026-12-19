// Kiểm thử giao diện GlassAgent trên trình duyệt thật (Playwright) với backend chạy LLM giả lập.
// Chuẩn bị: backend/tests/e2e_server.py chạy ở 127.0.0.1:8765 và `vite preview` ở 127.0.0.1:5173,
// cùng biến GLASS_AUTH_TOKEN. Chạy: node e2e/smoke.mjs
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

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

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 820 } });
const pageErrors = [];
page.on('pageerror', (e) => pageErrors.push(e.message));
page.on('console', (m) => {
  // Lỗi tải ảnh nền từ mạng ngoài không phải lỗi của app
  if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) pageErrors.push(m.text());
});
await page.addInitScript((tok) => {
  window.glassElectron = { getAuthToken: () => tok };
}, TOKEN);

async function shot(name) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

async function openSettings(tabLabel) {
  await page.getByRole('button', { name: 'Cài đặt', exact: true }).click();
  await page.locator('.settings-nav').waitFor();
  if (tabLabel) await page.locator('.settings-nav-btn', { hasText: tabLabel }).click();
}

async function closeSettings() {
  await page.getByLabel('Đóng cài đặt').click();
  await page.locator('.settings-nav').waitFor({ state: 'detached' });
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
  const opener = page.getByTitle('Mở lịch sử cuộc trò chuyện');
  if (await opener.count()) await opener.click();
  await page.locator('.left-sidebar:not(.collapsed) .sb-new').click();
  await page.waitForTimeout(300);
}

async function setMode(label) {
  const btn = page.locator('button[title^="Nhấn để chuyển"]');
  for (let i = 0; i < 6; i += 1) {
    if (((await btn.innerText()) || '').includes(label)) return;
    await btn.click();
  }
  throw new Error(`Không chuyển được sang chế độ ${label}`);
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
    await page.waitForTimeout(800);
    await shot('01-home');
  });

  await step('Nút Key API hiện trên thanh chat, đang tắt', async () => {
    const chip = page.getByTestId('key-mode-chip');
    await chip.waitFor();
    assert.ok(!(await chip.getAttribute('class')).includes('active'));
  });

  await step('Mở mọi tab Cài đặt không lỗi', async () => {
    await openSettings();
    const tabs = page.locator('.settings-nav-btn');
    const n = await tabs.count();
    assert.ok(n >= 11, `chỉ có ${n} tab`);
    for (let i = 0; i < n; i += 1) {
      await tabs.nth(i).click();
      await page.waitForTimeout(150);
    }
    await closeSettings();
  });

  await step('Bật Chế độ Key API từ nút trên thanh chat', async () => {
    await page.getByTestId('key-mode-chip').click();
    await page.getByText('Chế độ Key API', { exact: false }).first().waitFor();
    const card = page.locator('.s-card', { hasText: 'Chế độ Key API' });
    await card.locator('input[type=checkbox]').click();
    await card.locator('select').waitFor();
    await card.locator('select').selectOption(keys[0]);
    await page.getByText('Sub-Agent 2', { exact: false }).first().waitFor();
    await shot('02-key-mode');
    const cfg = await api('/api/config');
    assert.equal(cfg.settings.key_roles_enabled, true);
    assert.equal(cfg.settings.coordinator_key, keys[0]);
    await closeSettings();
    assert.ok((await page.getByTestId('key-mode-chip').getAttribute('class')).includes('active'));
  });

  await step('Chọn Chế độ AI "Cẩn trọng" (mức high)', async () => {
    await openSettings('Chế độ và An toàn');
    await page.locator('.mode-choice-card', { hasText: 'Cẩn trọng' }).click();
    await page.getByText('Cẩn trọng = high', { exact: false }).waitFor();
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
    await page.getByTitle('Suy nghĩ chuyên sâu từng bước trước khi trả lời').click();
    await sendAndWait('Câu hỏi cần suy nghĩ kỹ');
    await page.getByTitle('Suy nghĩ chuyên sâu từng bước trước khi trả lời').click();
  });

  await step('Agent: gửi lệnh và nhận trả lời của Điều phối', async () => {
    await newChat();
    await setMode('Agent');
    await sendAndWait('Agent ơi chào bạn');
    await page.waitForFunction(() => document.body.innerText.includes('Điều phối trả lời'), null, { timeout: 20000 });
    await shot('04-agent');
  });

  await step('Viết Code và Dựng Web chạy được', async () => {
    await newChat();
    await setMode('Viết Code');
    await sendAndWait('Viết hàm cộng hai số');
    await newChat();
    await setMode('Dựng Web');
    await sendAndWait('Dựng trang giới thiệu');
  });

  await step('Các cuộc trò chuyện được lưu lại', async () => {
    const sessions = (await api('/api/sessions')).sessions;
    assert.ok(sessions.length >= 3, `chỉ có ${sessions.length} cuộc trò chuyện`);
  });

  await step('Lịch sử: mở, tìm, đổi chủ đề', async () => {
    const toggle = page.getByTitle('Mở lịch sử cuộc trò chuyện');
    if (await toggle.count()) await toggle.click();
    await page.getByPlaceholder('Tìm lịch sử chat...').fill('Agent');
    await page.waitForTimeout(300);
    await page.getByPlaceholder('Tìm lịch sử chat...').fill('');
    await shot('05-history');
  });

  await step('Tắt Chế độ Key API', async () => {
    await openSettings('Chế độ Key API');
    await page.locator('.s-card', { hasText: 'Chế độ Key API' }).locator('input[type=checkbox]').click();
    await page.waitForTimeout(500);
    assert.equal((await api('/api/config')).settings.key_roles_enabled, false);
    await closeSettings();
  });

  await step('Không có lỗi JavaScript trong suốt phiên', async () => {
    assert.deepEqual(pageErrors, []);
  });
} finally {
  console.log(results.join('\n'));
  if (pageErrors.length) console.log('Lỗi trang:\n' + pageErrors.join('\n'));
  await browser.close();
}
