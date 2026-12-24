// Chế độ PREVIEW: chạy giao diện PC trong trình duyệt, không cần Electron và backend Python.
// - Mặc định: backend giả (mock) chạy ngay trong trình duyệt, có kịch bản chat/agent/duyệt/lỗi/điện thoại.
// - ?backend=real&token=...: dùng backend Python thật ở 127.0.0.1:8765 (chỉ giả lập phần Electron).
// File này chỉ được nạp bởi preview.html, KHÔNG ảnh hưởng app Electron thật.
import fixtures from './fixtures.json';

const API = 'http://127.0.0.1:8765';
const params = new URLSearchParams(window.location.search);
export const USE_REAL_BACKEND = params.get('backend') === 'real';
const REAL_TOKEN = params.get('token') || '';

const clone = (v) => JSON.parse(JSON.stringify(v));
const nowSec = () => Math.floor(Date.now() / 1000);
const uid = () => Math.random().toString(36).slice(2, 10);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------------------------------------------------------------- Electron giả
const noop = () => {};
window.glassElectron = {
  __preview: true,
  minimize: noop,
  maximize: noop,
  close: () => console.info('[preview] close()'),
  setPillMode: (enabled) => console.info('[preview] setPillMode', enabled),
  resizePill: noop,
  triggerKillSwitch: () => console.info('[preview] kill switch'),
  pickFolder: async () => 'C:\\Users\\Demo\\Documents\\BaoCao',
  openPath: async (p) => console.info('[preview] openPath', p),
  getAuthToken: () => (USE_REAL_BACKEND ? REAL_TOKEN : 'preview-token'),
  getPathForFile: (f) => (f && f.path) || `C:\\Users\\Demo\\Downloads\\${f?.name || 'file'}`,
  setWindowOpacity: noop,
  setAlwaysOnTop: noop,
  hideForCapture: async () => true,
  onGlobalKillSwitch: () => noop,
  onOpenGlassLens: () => noop,
  onSummon: (fn) => { window.__summon = fn; return noop; },
  keepWindow: noop,
  hotkeyListen: noop,
  hotkeyGet: async () => ({ wanted: 'Alt+Space', active: params.get('hotkey') === 'taken' ? 'Ctrl+Alt+Space' : 'Alt+Space' }),
  hotkeySet: async (combo) => ({ wanted: combo, active: combo, ok: /Ctrl|Alt|Win/.test(combo) }),
};

// ---------------------------------------------------------------- Dữ liệu giả
const db = {
  config: clone(fixtures.config),
  usage: clone(fixtures.usage),
  mobile: clone(fixtures.mobile),
  mobileFiles: {
    receive_dir: 'C:\\Users\\Demo\\Downloads\\GlassAgent',
    receive_files: true,
    transfers: [
      { id: 'demo-f1', direction: 'in', name: 'Bữa tiệc.mp4', size: 48_300_000, done: 48_300_000, state: 'done', error: '', device: 'Pixel 8 (demo)', kind: 'video', path: 'C:\\Users\\Demo\\Downloads\\GlassAgent\\Bữa tiệc.mp4' },
    ],
  },
  sessions: [
    {
      id: 'demo-s1',
      title: 'Tóm tắt báo cáo tuần',
      created_at: nowSec() - 7200,
      updated_at: nowSec() - 3600,
      messages: [
        { role: 'user', content: 'Tóm tắt giúp mình báo cáo doanh thu tuần này', ts: Date.now() - 3600e3 },
        {
          role: 'assistant',
          agent: 'chat',
          agentName: 'Lumi',
          target: 'Bạn',
          model: 'gemini-2.5-flash',
          content:
            '**Doanh thu tuần:** tăng 12% so với tuần trước.\n\n- Kênh online chiếm 64%\n- Sản phẩm bán chạy: *Gói Pro*\n- Cần theo dõi: tỉ lệ hoàn đơn tăng nhẹ (2,1%)',
          ts: Date.now() - 3590e3,
        },
      ],
    },
  ],
  playbooks: [
    {
      id: 'pb-1',
      title: 'Mở Gmail và đọc thư mới',
      keywords: ['gmail', 'email'],
      preferred_mode: 'cdp',
      platform: 'pc',
      source: 'learned',
      steps: ['Mở https://mail.google.com bằng Chrome', 'Đọc danh sách thư chưa đọc', 'Tóm tắt 5 thư mới nhất'],
      fallback_notes: '',
      created_at: nowSec() - 86400,
      updated_at: nowSec() - 86400,
    },
    {
      id: 'pb-2',
      title: 'Bật Wi-Fi và mở Zalo (Kĩ Năng điện thoại)',
      keywords: ['zalo'],
      preferred_mode: 'android',
      platform: 'android',
      source: 'android',
      steps: ['Bật Wi-Fi', 'Mở Zalo'],
      created_at: nowSec() - 4000,
      updated_at: nowSec() - 4000,
    },
  ],
  skills: [
    { id: 'sk1', name: 'Tìm tai nghe trên shop rồi lọc giá', phrase: 'tìm {{từ khóa}} trên shop rồi lọc giá', params: [{ name: 'từ khóa', example: 'tai nghe' }], ask: 'tìm tai nghe trên shop rồi lọc giá', enabled: true, runs: 6, tokens_saved: 148200, draft: false,
      steps: ['Chrome CDP mở trang: https://shop.vn/', 'Nhập vào “Tìm sản phẩm” trên trang web: "{{từ khóa}}"', 'Bấm “Lọc giá” trên trang web'] },
    { id: 'sk2', name: 'Xuất báo cáo bán hàng tháng này', phrase: 'xuất báo cáo bán hàng tháng này', params: [], ask: 'xuất báo cáo bán hàng tháng này', enabled: false, runs: 2, tokens_saved: 0, draft: false, steps: ['Click chuột trái “Báo cáo”', 'Click chuột trái “Xuất”', 'Click chuột trái “Lưu”'] },
  ],
  habits: [
    { said: 'tat wifi', to: '05', op: 'off', say: '', count: 6, last: 3, name: 'Tắt Wi-Fi' },
    { said: 'hẹn giờ', to: '41', op: '', say: 'hẹn giờ 10 phút', count: 3, last: 2, name: 'Hẹn giờ 10 phút' },
    { said: 'khóa máy tính', to: 'always_ai', op: '', say: '', count: 1, last: 1, name: 'Hỏi AI' },
  ],
  memories: [
    { id: 'm1', category: 'preference', content: 'Quýt thích câu trả lời ngắn, có gạch đầu dòng.', created_at: nowSec() - 9000 },
  ],
  schedules: [
    {
      id: 'sc1',
      title: 'Tổng hợp email mỗi sáng',
      prompt: 'Đọc email mới và tóm tắt',
      cron: '0 8 * * *',
      enabled: true,
      next_run: nowSec() + 3600 * 5,
    },
  ],
  gallery: [],
  mcp: [
    { name: 'Tệp Tài liệu', where: 'npx', enabled: true, state: 'on', error: '', tools: [['list_directory', 'green'], ['read_text_file', 'green'], ['search_files', 'green'], ['write_file', 'orange'], ['move_file', 'orange']].map(([name, tier]) => ({ name, tier, raised: false, description: '' })) },
    { name: 'GitHub', where: 'api.githubcopilot.com', enabled: true, state: 'error', error: 'Máy chủ MCP từ chối mã truy cập. Hãy kiểm tra lại mã.', tools: [] },
    { name: 'Notion', where: 'npx', enabled: false, state: 'off', error: '', tools: [] },
  ],
  logs: {},
};
// ?look=dark, ?wallpaper=black: mở sẵn một màu hoặc hình nền để xem hoặc chụp ảnh.
for (const [param, key] of [['look', 'lumi_look'], ['wallpaper', 'lumi_wallpaper'], ['mode', 'app_mode']]) {
  if (params.get(param)) db.config.settings[key] = params.get(param);
}

// Bản xem thử vào thẳng màn hình chính; ?intro=1 và ?tour=1 để xem mở đầu và hướng dẫn.
db.config.settings.intro_on_open = params.has('intro');
db.config.settings.tour_done = !params.has('tour');

function session(id) {
  return db.sessions.find((s) => s.id === id);
}
function ensureSession(id) {
  let s = session(id);
  if (!s) {
    s = { id: id || uid(), title: 'Phiên mới', created_at: nowSec(), updated_at: nowSec(), messages: [] };
    db.sessions.push(s);
  }
  return s;
}
function lanDoctor() {
  const kind = params.get('lan');
  const rule = 'netsh advfirewall firewall add rule name="GlassAgent LAN 3777" dir=in action=allow';
  return {
    supported: Boolean(kind),
    port: 3777,
    network: kind === 'public' ? 'public' : 'private',
    network_name: 'Home_5G',
    subnet: { mismatch: kind === 'subnet', pc_ip: '192.168.1.100', phone_ip: '172.20.10.4', phone_name: 'iPhone 17' },
    firewall: kind === 'firewall' && !db.lanFixed ? 'blocked' : 'open',
    commands: [`${rule} protocol=TCP localport=3777,3779 profile=private`, `${rule} protocol=UDP localport=3778 profile=private`],
  };
}

function pushMsg(sid, msg) {
  const s = ensureSession(sid);
  s.messages.push(msg);
  s.updated_at = nowSec();
  if (s.title === 'Phiên mới' || s.title === 'Phiên làm việc mới') {
    const firstUser = s.messages.find((m) => m.role === 'user');
    if (firstUser) s.title = String(firstUser.content).split('\n')[0].slice(0, 48);
  }
}
function findKey(provider, keyId) {
  return (db.config.providers[provider]?.keys || []).find((k) => k.id === keyId);
}

// ---------------------------------------------------------------- REST giả
const routes = [
  ['GET', /^\/api\/health$/, () => ({ ok: true, preview: true })],
  ['GET', /^\/api\/config$/, () => db.config],
  ['GET', /^\/api\/usage$/, () => db.usage],
  ['POST', /^\/api\/usage\/reset$/, () => ({ ok: true })],
  ['GET', /^\/api\/media\/themes$/, () => ({ ok: true, items: {}, cached_count: 0, total_count: 0 })],
  ['GET', /^\/api\/gallery\/images$/, () => ({ ok: true, dir: 'C:\\Users\\Demo\\GlassAgent\\images', images: db.gallery })],
  ['DELETE', /^\/api\/gallery\/file\/(.+)$/, (m) => {
    db.gallery = db.gallery.filter((g) => g.filename !== decodeURIComponent(m[1]));
    return { ok: true };
  }],
  ['POST', /^\/api\/screen\/capture$/, () => ({ ok: true, path: 'C:\\Temp\\capture.png', data_url: '' })],
  ['POST', /^\/api\/keys$/, (_m, body) => {
    const p = db.config.providers[body.provider];
    if (!p) throw httpErr(400, 'Nhà cung cấp không hỗ trợ');
    if (!String(body.api_key || '').trim()) throw httpErr(400, 'API key không được để trống.');
    const raw = String(body.api_key).trim();
    const entry = {
      id: uid().slice(0, 8),
      label: body.label || `${body.provider.toUpperCase()} Key`,
      enabled: true,
      status: 'untested',
      billing_tier: 'auto',
      last_latency_ms: null,
      last_error: null,
      created_at: nowSec(),
      masked_key: raw.length > 10 ? `${raw.slice(0, 6)}...${raw.slice(-4)}` : '***',
    };
    p.keys.push(entry);
    return { ok: true, key: entry, config: db.config };
  }],
  ['PATCH', /^\/api\/keys\/([^/]+)\/([^/]+)$/, (m, body) => {
    const k = findKey(m[1], m[2]);
    if (k) Object.assign(k, body || {});
    return { ok: true, key: k, config: db.config };
  }],
  ['DELETE', /^\/api\/keys\/([^/]+)\/([^/]+)$/, (m) => {
    const p = db.config.providers[m[1]];
    if (p) p.keys = p.keys.filter((k) => k.id !== m[2]);
    return { ok: true, config: db.config };
  }],
  ['POST', /^\/api\/models\/fetch$/, (_m, body) => ({
    ok: true,
    models: db.config.providers[body.provider]?.cached_models || [],
  })],
  ['POST', /^\/api\/test-connection$/, async (_m, body) => {
    await sleep(500);
    const k = body.key_id && findKey(body.provider, body.key_id);
    if (k) Object.assign(k, { status: 'ok', last_latency_ms: 300 + Math.round(Math.random() * 400) });
    if (body.api_key === 'sai') return { ok: false, status_hint: 'invalid', error: 'preview' };
    return { ok: true, latency_ms: k?.last_latency_ms || 420, message: 'Kết nối OK (preview)' };
  }],
  ['PUT', /^\/api\/roles$/, (_m, body) => {
    db.config.model_roles = { ...db.config.model_roles, ...(body || {}) };
    return { ok: true, config: db.config };
  }],
  ['PUT', /^\/api\/settings$/, (_m, body) => {
    db.config.settings = { ...db.config.settings, ...(body || {}) };
    return { ok: true, config: db.config, settings: db.config.settings };
  }],
  ['DELETE', /^\/api\/always-allowed\/(.+)$/, (m) => {
    const t = decodeURIComponent(m[1]);
    db.config.always_allowed_actions = (db.config.always_allowed_actions || []).filter((a) => a !== t);
    return { ok: true, config: db.config };
  }],
  ['GET', /^\/api\/mcp$/, () => ({ ok: true, servers: db.mcp })],
  ['POST', /^\/api\/mcp$/, (_m, body) => {
    for (const [name, cfg] of Object.entries(JSON.parse(body.config).mcpServers)) db.mcp.push({ name, where: cfg.command || new URL(cfg.url).hostname, enabled: true, state: 'on', error: '', tools: db.mcp[0].tools });
    return { ok: true, servers: db.mcp };
  }],
  ['PATCH', /^\/api\/mcp\/([^/]+)$/, (m, body) => {
    const s = db.mcp.find((x) => x.name === decodeURIComponent(m[1]));
    if (body.enabled != null) Object.assign(s, { enabled: body.enabled, state: body.enabled ? 'on' : 'off' });
    if (body.tool) Object.assign(s.tools.find((t) => t.name === body.tool), { raised: body.ask, tier: body.ask ? 'orange' : 'green' });
    return { ok: true, servers: db.mcp };
  }],
  ['DELETE', /^\/api\/mcp\/([^/]+)$/, (m) => { db.mcp = db.mcp.filter((x) => x.name !== decodeURIComponent(m[1])); return { ok: true, servers: db.mcp }; }],
  ['POST', /^\/api\/mcp\/([^/]+)\/test$/, async () => { await sleep(400); return { ok: true, servers: db.mcp }; }],
  ['GET', /^\/api\/daily-playbooks$/, () => ({
    groups: [{
      name: 'Tin tức, tra cứu',
      playbooks: [
        { id: 'daily_gold', title: 'Giá vàng hôm nay', keywords: ['giá vàng'], preferred_mode: 'browser_cdp', ask: '', example: '', fallback_notes: '', steps: ['Mở trang SJC đọc giá vàng miếng và vàng nhẫn.', 'Báo mua vào, bán ra và giờ cập nhật.'] },
        { id: 'daily_price_compare', title: 'So sánh giá sản phẩm', keywords: ['so sánh giá'], preferred_mode: 'browser_cdp', ask: 'Bạn muốn xem giá sản phẩm nào?', example: 'máy in HP 107w', fallback_notes: '', steps: ['Tìm đúng tên sản phẩm trên Google.', 'Đọc giá ở ít nhất 4 nơi bán và lập bảng.'] },
      ],
    }],
  })],
  ['GET', /^\/api\/playbooks$/, () => ({ ok: true, playbooks: db.playbooks })],
  ['POST', /^\/api\/playbooks$/, (_m, body) => {
    const pb = { id: uid(), created_at: nowSec(), updated_at: nowSec(), platform: 'pc', keywords: [], steps: [], ...body };
    pb.steps = (pb.steps || []).map(String);
    db.playbooks.push(pb);
    return { ok: true, playbook: pb };
  }],
  ['DELETE', /^\/api\/playbooks\/(.+)$/, (m) => {
    db.playbooks = db.playbooks.filter((p) => p.id !== m[1]);
    return { ok: true };
  }],
  ['GET', /^\/api\/bug-report$/, () => ({ connected: true, repo: 'glassagent-gop-y', default_repo: 'glassagent-gop-y', waiting: [], sent: [] })],
  ['GET', /^\/api\/skills$/, () => ({ skills: db.skills.filter((s) => !s.gone) })],
  ['GET', /^\/api\/skills\/(\w+)$/, (m) => ({ skill: db.skills.find((s) => s.id === m[1]) || null })],
  ['PATCH', /^\/api\/skills\/(\w+)$/, (m, body) => { Object.assign(db.skills.find((s) => s.id === m[1]), body); return { skills: db.skills.filter((s) => !s.gone) }; }],
  ['DELETE', /^\/api\/skills\/(\w+)$/, (m) => { db.skills.find((s) => s.id === m[1]).gone = true; return { skills: db.skills.filter((s) => !s.gone) }; }],
  ['POST', /^\/api\/skills\/(\w+)\/restore$/, (m) => { db.skills.find((s) => s.id === m[1]).gone = false; return { skills: db.skills.filter((s) => !s.gone) }; }],
  ['GET', /^\/api\/habits$/, () => ({ habits: db.habits })],
  ['DELETE', /^\/api\/habits$/, () => { db.habits = []; return { habits: [] }; }],
  ['POST', /^\/api\/habits\/forget$/, (_m, body) => { db.habits = db.habits.filter((h) => h.said !== body.said); return { habits: db.habits }; }],
  ['POST', /^\/api\/habits\/restore$/, (_m, body) => { db.habits = [...db.habits, body].sort((a, b) => b.last - a.last); return { habits: db.habits }; }],
  ['GET', /^\/api\/memories$/, () => ({ ok: true, memories: db.memories })],
  ['POST', /^\/api\/memories$/, (_m, body) => {
    const mem = { id: uid(), created_at: nowSec(), ...body };
    db.memories.push(mem);
    return { ok: true, memory: mem };
  }],
  ['DELETE', /^\/api\/memories\/(.+)$/, (m) => {
    db.memories = db.memories.filter((x) => x.id !== m[1]);
    return { ok: true };
  }],
  ['GET', /^\/api\/schedules$/, () => ({ ok: true, schedules: db.schedules })],
  ['POST', /^\/api\/schedules$/, (_m, body) => {
    const sc = { id: uid(), enabled: true, next_run: nowSec() + 3600, ...body };
    db.schedules.push(sc);
    return { ok: true, schedule: sc };
  }],
  ['PATCH', /^\/api\/schedules\/([^/]+)$/, (m, body) => {
    const sc = db.schedules.find((x) => x.id === m[1]);
    if (sc) Object.assign(sc, body || {});
    return { ok: true, schedule: sc };
  }],
  ['DELETE', /^\/api\/schedules\/([^/]+)$/, (m) => {
    db.schedules = db.schedules.filter((x) => x.id !== m[1]);
    return { ok: true };
  }],
  ['POST', /^\/api\/schedules\/([^/]+)\/run$/, () => ({ ok: true })],
  ['POST', /^\/api\/code\/run$/, async (_m, body) => {
    await sleep(300);
    return { ok: true, stdout: `(preview) Đã chạy ${body.language}: ${String(body.code || '').split('\n').length} dòng\n`, stderr: '', exit_code: 0 };
  }],
  ['POST', /^\/api\/folder\/scan$/, (_m, body) => ({
    ok: true,
    folder_path: body.folder_path,
    files: [
      { name: 'BaoCao_T11.docx', size: 48213 },
      { name: 'DoanhThu.xlsx', size: 120344 },
    ],
  })],
  ['POST', /^\/api\/folder\/export$/, () => ({ ok: true, path: 'C:\\Users\\Demo\\Documents\\BaoCao\\ket_qua.md' })],
  ['GET', /^\/api\/sessions$/, () => ({
    ok: true,
    sessions: [...db.sessions].sort((a, b) => (b.pinned ? 1 : 0) - (a.pinned ? 1 : 0) || b.updated_at - a.updated_at),
  })],
  ['POST', /^\/api\/sessions$/, (_m, body) => {
    const s = { id: uid(), title: body.title || 'Phiên mới', created_at: nowSec(), updated_at: nowSec(), messages: [] };
    db.sessions.push(s);
    return { ok: true, session: s };
  }],
  ['PATCH', /^\/api\/sessions\/([^/]+)$/, (m, body) => {
    const s = session(m[1]);
    if (s) Object.assign(s, body || {});
    return { ok: true, session: s };
  }],
  ['POST', /^\/api\/sessions\/([^/]+)\/compact$/, (m) => ({ ok: true, session: session(m[1]) })],
  ['DELETE', /^\/api\/sessions\/([^/]+)$/, (m) => {
    db.sessions = db.sessions.filter((s) => s.id !== m[1]);
    return { ok: true };
  }],
  ['GET', /^\/api\/fs\/quick-pick/, () => ({
    ok: true,
    items: [
      { name: 'BaoCao_T11.docx', path: 'C:\\Users\\Demo\\Documents\\BaoCao_T11.docx', is_dir: false },
      { name: 'Downloads', path: 'C:\\Users\\Demo\\Downloads', is_dir: true },
    ],
  })],
  ['GET', /^\/api\/backup\/export/, () => ({ ok: true, data: { version: 1, config: db.config, sessions: db.sessions } })],
  ['POST', /^\/api\/backup\/import$/, () => ({ ok: true, imported: { sessions: 0 } })],
  ['GET', /^\/api\/sessions\/([^/]+)\/log$/, (m) => ({ entries: db.logs[m[1]] || [] })],
  ['POST', /^\/api\/agent\/pause$/, () => ({ ok: true })],
  ['POST', /^\/api\/agent\/stop$/, (_m, _b, u) => {
    liveAgents(u.searchParams.get('session_id')).forEach((a) => a.stop('Người dùng bấm nút Dừng.'));
    return { ok: true };
  }],
  ['POST', /^\/api\/agent\/approval$/, (_m, body) => {
    liveAgents(body.session_id).forEach((a) => a.resolveApproval(body.decision));
    return { ok: true };
  }],
  ['POST', /^\/api\/agent\/resume$/, (_m, _b, u) => {
    liveAgents(u.searchParams.get('session_id')).forEach((a) => a.resumeQuota());
    return { ok: true };
  }],
  // ?phones=2 để xem cảnh ba máy nối chéo
  ['GET', /^\/api\/mobile\/status$/, () => {
    const extra = Array.from({ length: Math.max(0, Number(params.get('phones') || 1) - 1) }, (_, i) => ({ ...fixtures.mobile.clients[0], id: `dev-x${i}`, device_name: 'iPhone 17 (demo)', platform: 'ios' }));
    const live = params.get('lan') || !db.mobile.clients.length ? [] : [...db.mobile.clients, ...extra];
    return { ...db.mobile, clients: live.map((c) => ({ ...c, last_seen: nowSec() - 3 })) };
  }],
  ['PUT', /^\/api\/mobile\/settings$/, (_m, body) => {
    db.mobile.settings = { ...db.mobile.settings, ...(body || {}) };
    return { ok: true, ...db.mobile };
  }],
  // ?lan=firewall | public | subnet để xem thẻ báo lỗi cầu nối
  ['GET', /^\/api\/mobile\/doctor$/, () => lanDoctor()],
  ['POST', /^\/api\/mobile\/doctor\/open-port$/, async () => {
    await sleep(900);
    db.lanFixed = true;
    return lanDoctor();
  }],
  ['POST', /^\/api\/mobile\/pin$/, () => {
    db.mobile.pin = { code: String(Math.floor(Math.random() * 1e6)).padStart(6, '0'), expires_at: nowSec() + 600 };
    return db.mobile.pin;
  }],
  ['POST', /^\/api\/mobile\/token\/regenerate$/, () => {
    db.mobile.qr.token = uid() + uid();
    return { ok: true, ...db.mobile };
  }],
  ['POST', /^\/api\/mobile\/send$/, (_m, body) => {
    setTimeout(() => emit({ type: 'mobile_log', message: `Điện thoại (demo) đã nhận gói ${body.type}.` }), 400);
    return { ok: true, sent: db.mobile.clients.length };
  }],
  ['POST', /^\/api\/mobile\/push-playbooks$/, () => ({ ok: true, playbooks: db.playbooks.filter((p) => p.platform !== 'android').length })],
  ['POST', /^\/api\/mobile\/run-on-phone\/(.+)$/, (m) => {
    const pb = db.playbooks.find((p) => p.id === decodeURIComponent(m[1]));
    setTimeout(() => emit({ type: 'mobile_log', message: `Điện thoại (demo) đang chạy Kĩ Năng: ${pb?.title || m[1]}` }), 400);
    return { ok: true, sent: db.mobile.clients.length };
  }],
  ['POST', /^\/api\/mobile\/sync-keys$/, () => {
    // Điện thoại demo có 1 key Groq mới và 1 key trùng với PC
    const p = db.config.providers.groq;
    let added = 0;
    if (p && !p.keys.some((k) => k.masked_key === 'gsk_de...3456')) {
      p.keys.push({ id: uid(), label: 'Từ Pixel 8 (demo)', masked_key: 'gsk_de...3456', enabled: true, status: 'untested', billing_tier: 'auto' });
      added = 1;
    }
    return { ok: true, added, skipped: 2 - added, unsupported: [], device: 'Pixel 8 (demo)', config: clone(db.config) };
  }],
  ['GET', /^\/api\/mobile\/files$/, () => clone(db.mobileFiles)],
  ['POST', /^\/api\/mobile\/files\/send$/, (_m, body) => {
    const sent = (body.paths || []).map((path) => ({
      id: uid(), direction: 'out', name: path.split('\\').pop(), size: 6_000_000, done: 0, state: 'running', error: '', device: 'Pixel 8 (demo)', kind: 'image', path,
    }));
    for (const t of sent) {
      db.mobileFiles.transfers.unshift(t);
      for (let i = 1; i <= 5; i += 1) {
        setTimeout(() => {
          if (t.state !== 'running') return;
          t.done = (t.size * i) / 5;
          if (i === 5) t.state = 'done';
          emit({ type: 'mobile_file', transfer: { ...t } });
        }, i * 500);
      }
    }
    return { ok: sent.length > 0, sent: clone(sent), rejected: [] };
  }],
  ['POST', /^\/api\/mobile\/files\/clear$/, () => {
    db.mobileFiles.transfers = db.mobileFiles.transfers.filter((t) => t.state === 'running');
    return clone(db.mobileFiles);
  }],
  ['POST', /^\/api\/mobile\/files\/open-dir$/, () => ({ ok: true, path: db.mobileFiles.receive_dir })],
  ['POST', /^\/api\/mobile\/files\/cancel-all$/, () => {
    db.mobileFiles.transfers.filter((t) => t.state === 'running').forEach((t) => { t.state = 'canceled'; });
    return { ok: true };
  }],
  ['POST', /^\/api\/mobile\/files\/(.+)\/cancel$/, (m) => {
    const t = db.mobileFiles.transfers.find((x) => x.id === m[1]);
    if (t) t.state = 'canceled';
    return { ok: Boolean(t) };
  }],
  ['GET', /^\/api\/mobile\/camera\/latest$/, () => ({ ok: true, frame: null })],
];

function httpErr(status, detail) {
  const e = new Error(detail);
  e.status = status;
  e.detail = detail;
  return e;
}

function jsonResponse(status, data) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } });
}

const realFetch = window.fetch.bind(window);
if (!USE_REAL_BACKEND) {
  window.fetch = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : input.url;
    if (!url.startsWith(API)) return realFetch(input, init);
    const u = new URL(url);
    const method = (init.method || 'GET').toUpperCase();
    let body = {};
    try {
      body = init.body ? JSON.parse(init.body) : {};
    } catch (_) {}
    await sleep(60 + Math.random() * 120);
    for (const [m, re, fn] of routes) {
      if (m !== method) continue;
      const match = u.pathname.match(re);
      if (!match) continue;
      try {
        return jsonResponse(200, await fn(match, body, u));
      } catch (e) {
        return jsonResponse(e.status || 500, { detail: e.detail || String(e.message || e) });
      }
    }
    console.warn('[preview] Chưa có route giả cho', method, u.pathname);
    return jsonResponse(200, { ok: true, preview: true });
  };
}

// ---------------------------------------------------------------- WebSocket giả
const sockets = new Set();
function emit(evt) {
  if (evt.type === 'agent_message') {
    const { type, session_id, ...msg } = evt;
    pushMsg(session_id, { role: 'assistant', ...msg });
  } else if (evt.type === 'message_stream_end') {
    pushMsg(evt.session_id, { ...evt.message, role: 'assistant', streaming: false });
  }
  const raw = JSON.stringify(evt);
  sockets.forEach((s) => s._deliver(raw));
}

const RealWebSocket = window.WebSocket;
class MockSocket {
  constructor(url) {
    this.url = url;
    this.readyState = 0;
    this.onopen = null;
    this.onmessage = null;
    this.onclose = null;
    this.onerror = null;
    setTimeout(() => {
      this.readyState = 1;
      sockets.add(this);
      this.onopen?.({});
      this._deliver(JSON.stringify({ type: 'state_sync', state: { runs: liveAgents().map((a) => ({ session_id: a.sid, status: a.status, chat_mode: a.mode })) } }));
    }, 150);
  }
  _deliver(raw) {
    if (this.readyState === 1) this.onmessage?.({ data: raw });
  }
  send(raw) {
    let data = {};
    try {
      data = JSON.parse(raw);
    } catch (_) {
      return;
    }
    if (data.type === 'start_run') agentFor(ensureSession(data.session_id).id).start(data);
  }
  close() {
    this.readyState = 3;
    sockets.delete(this);
    this.onclose?.({});
  }
}
MockSocket.CONNECTING = 0;
MockSocket.OPEN = 1;
MockSocket.CLOSING = 2;
MockSocket.CLOSED = 3;

if (!USE_REAL_BACKEND) {
  window.WebSocket = function (url, protocols) {
    if (String(url).startsWith('ws://127.0.0.1:8765')) return new MockSocket(url);
    return new RealWebSocket(url, protocols);
  };
  Object.assign(window.WebSocket, { CONNECTING: 0, OPEN: 1, CLOSING: 2, CLOSED: 3 });
}

// ---------------------------------------------------------------- Agent giả (kịch bản)
const agentKind = {
  status: 'idle',
  mode: 'agent',
  runId: 0,
  approvalResolver: null,
  quotaResolver: null,

  emit(evt) {
    emit({ session_id: this.sid, ...evt });
  },
  stop(reason) {
    if (this.status === 'idle') return;
    this.runId += 1;
    this.approvalResolver?.('deny');
    this.status = 'idle';
    this.emit({ type: 'run_finished', status: 'idle', message: reason });
  },
  resolveApproval(decision) {
    const r = this.approvalResolver;
    this.approvalResolver = null;
    r?.(decision || 'deny');
  },
  resumeQuota() {
    const r = this.quotaResolver;
    this.quotaResolver = null;
    r?.();
  },

  async start(data) {
    if (this.status !== 'idle') {
      this.emit({ type: 'error', busy: true, message: 'Phiên này đang chạy. Hãy dừng trước khi chạy mới.' });
      return;
    }
    const myRun = ++this.runId;
    const alive = () => this.runId === myRun;
    const sid = ensureSession(data.session_id).id;
    const prompt = String(data.prompt || '');
    pushMsg(sid, { role: 'user', content: prompt, ts: Date.now() });
    const mode = data.chat_mode || 'agent';
    this.mode = mode;
    ensureSession(sid).mode = mode;
    this.status = 'running';
    this.emit({
      type: 'run_started',
      session_id: sid,
      chat_mode: mode,
      time_limit_sec: data.time_limit_sec || 300,
      auto_minimize_to_pill: db.config.settings.auto_minimize_to_pill,
    });
    const low = prompt.toLowerCase();
    try {
      if (low.includes('#loi') || low.includes('#lỗi')) {
        await sleep(700);
        throw new Error('Lỗi giả lập: API trả về 500 (preview).');
      }
      const failed = low.match(/#(quota|key|mang|ban|nokey)/)?.[1];
      if (failed && mode === 'chat') {
        await sleep(400);
        const problem = this.problem(failed);
        if (failed === 'ban' || failed === 'nokey') throw Object.assign(new Error(`${problem.title}. ${problem.body}`), { problem });
        await this.pauseFor(problem);
        if (!alive()) return;
      }
      if (low.includes('#hoi')) {
        this.status = 'waiting_approval';
        this.emit({ type: 'approval_required', step: 1, action: { type: 'local' }, description: 'Ý bạn là đặt báo thức 07:00 sáng mai phải không?', can_always: false, others: ['đặt báo thức 19:00 hôm nay', 'nhắc việc lúc 07:00 sáng mai'] });
        const decision = await new Promise((r) => (this.approvalResolver = r));
        if (!alive()) return;
        this.status = 'running';
        pushMsg(sid, { role: 'assistant', agent: 'local', agentName: 'Lumi', content: decision === 'deny' ? 'Đã hủy, chưa làm gì cả.' : 'Đã đặt báo thức.', ts: Date.now() });
      } else if (mode === 'chat') await this.chat(sid, prompt, data, alive);
      else if (mode === 'image_gen') await this.image(sid, prompt, alive);
      else if (mode === 'web_builder' || mode === 'code_studio') await this.code(sid, prompt, mode, alive);
      else await this.computerUse(sid, prompt, data, alive);
      if (!alive()) return;
      this.status = 'idle';
      if (mode === 'agent') this.addLog({ kind: 'end', status: 'done' });
      this.emit({ type: 'run_finished', status: 'idle', session_id: sid, message: 'Đã hoàn tất.' });
    } catch (e) {
      if (!alive()) return;
      this.status = 'idle';
      if (e.problem) pushMsg(sid, { role: 'assistant', agent: 'coord', agentName: 'Điều phối', content: e.message, ts: Date.now() });
      this.emit({ type: 'error', message: e.message, problem: e.problem });
      this.emit({ type: 'run_finished', status: 'error', error: true, session_id: sid, message: e.message });
    }
  },

  // Cùng hình dạng với backend/ai_problems.py
  problem(name) {
    const gemini = { provider: 'gemini', label: 'Gemini', retry_at: null, auto_retry_at: null, backup: null };
    return {
      quota: { ...gemini, kind: 'quota', code: 'HTTP 429', title: 'Gemini đã hết lượt dùng', body: 'Đổi sang nguồn khác hoặc thêm key mới là chạy tiếp.', retry_at: Date.now() + 8048000, backup: { provider: 'groq', label: 'Groq', model: 'openai/gpt-oss-120b' } },
      key: { ...gemini, kind: 'auth', code: 'HTTP 401', title: 'Key Gemini không dùng được', body: 'Key đã hết hạn, bị thu hồi hoặc dán thiếu ký tự.' },
      mang: { ...gemini, kind: 'network', code: 'Không có kết nối', title: 'Mất kết nối tới máy chủ AI', body: 'Lumi đang tự thử lại. Bạn kiểm tra mạng nhé.', auto_retry_at: Date.now() + 5000 },
      ban: { ...gemini, kind: 'busy', code: 'HTTP 503', title: 'Gemini đang quá tải', body: 'Thường vài phút là hết.' },
      nokey: { ...gemini, provider: '', label: 'Nguồn AI', kind: 'no_key', code: '', title: 'Chưa có key AI nào đang bật', body: 'Groq và Gemini có gói miễn phí.' },
    }[name];
  },
  async pauseFor(problem) {
    this.status = 'paused_quota';
    this.emit({ type: 'quota_paused', provider: problem.provider, message: `${problem.title}. ${problem.body}`, problem });
    await new Promise((r) => {
      this.quotaResolver = r;
      if (problem.auto_retry_at) setTimeout(r, problem.auto_retry_at - Date.now());
    });
    this.status = 'running';
    this.emit({ type: 'status', status: 'running', message: 'Đang thử lại với nguồn AI.', retrying: true });
    await sleep(900);
    this.emit({ type: 'ai_recovered' });
  },

  async stream(sid, base, text, alive) {
    const id = uid();
    const msg = { id, ts: Date.now(), content: '', streaming: true, ...base };
    this.emit({ type: 'message_stream_start', session_id: sid, message: msg });
    const words = text.split(/(\s+)/);
    let acc = '';
    for (let i = 0; i < words.length; i += 3) {
      if (!alive()) {
        this.emit({ type: 'message_stream_abort', session_id: sid, id });
        return;
      }
      const delta = words.slice(i, i + 3).join('');
      acc += delta;
      this.emit({ type: 'message_stream_delta', session_id: sid, id, delta });
      await sleep(45);
    }
    this.emit({ type: 'message_stream_end', session_id: sid, message: { ...msg, content: acc, streaming: false } });
  },

  async chat(sid, prompt, data, alive) {
    const role = db.config.model_roles.chat || {};
    if (data.chat_search) {
      this.emit({ type: 'status', status: 'running', phase: 'searching', message: `Đang tìm kiếm Google: ${prompt.slice(0, 54)}...` });
      await sleep(900);
    }
    if (data.chat_thinking) {
      this.emit({ type: 'status', status: 'running', phase: 'thinking', message: 'Đang suy nghĩ...' });
      await sleep(1100);
    }
    this.emit({ type: 'status', status: 'running', phase: 'answering', message: 'Đang viết câu trả lời...' });
    const answer =
      `Đây là câu trả lời **giả lập** cho: _"${prompt.slice(0, 80)}"_\n\n` +
      '- Giao diện chạy ở chế độ **Preview** trong trình duyệt\n' +
      '- Không gọi API thật, không tốn quota\n' +
      '- Dùng để soát bố cục, màu sắc, luồng bấm\n\n' +
      '```js\nconsole.log("Xin chào từ GlassAgent preview");\n```\n\n' +
      'Gõ `#lỗi` để thử luồng lỗi, `#quota` ở chế độ Agent để thử hết quota.';
    await this.stream(
      sid,
      {
        agent: 'chat',
        agentName: 'Lumi',
        target: 'Bạn',
        model: `${role.provider || 'gemini'} · ${role.model || 'gemini-2.5-flash'}`,
        thinking: data.chat_thinking ? 'Người dùng đang hỏi trong chế độ preview. Trả lời ngắn, có ví dụ.' : undefined,
        thinking_duration_sec: data.chat_thinking ? 1.1 : undefined,
      },
      answer,
      alive
    );
  },

  async image(sid, prompt, alive) {
    this.emit({ type: 'status', status: 'running', phase: 'generating', message: 'AI đang vẽ ảnh...' });
    await sleep(1400);
    if (!alive()) return;
    const hue = Math.floor(Math.random() * 360);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="768" height="768"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="hsl(${hue},80%,60%)"/><stop offset="1" stop-color="hsl(${(hue + 120) % 360},80%,35%)"/></linearGradient></defs><rect width="768" height="768" fill="url(#g)"/><circle cx="384" cy="384" r="190" fill="rgba(255,255,255,.25)"/><text x="384" y="400" font-family="sans-serif" font-size="38" text-anchor="middle" fill="#fff">Ảnh preview</text></svg>`;
    const dataUrl = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
    const filename = `preview_${Date.now()}.svg`;
    db.gallery.unshift({ filename, url: dataUrl, data_url: dataUrl, created_at: nowSec(), prompt });
    this.emit({
      type: 'agent_message',
      session_id: sid,
      agent: 'image',
      agentName: 'AI Tạo ảnh',
      target: 'Bạn',
      model: 'gemini-2.5-flash-image',
      content: `Đã tạo ảnh cho: ${prompt.slice(0, 80)}`,
      generated_image: { data_url: dataUrl, filename, prompt },
      ts: Date.now(),
    });
  },

  async code(sid, prompt, mode, alive) {
    const isWeb = mode === 'web_builder';
    this.emit({ type: 'status', status: 'running', phase: 'coding', message: isWeb ? 'Đang dựng giao diện web...' : 'Đang viết code...' });
    const code = isWeb
      ? `<!doctype html>\n<html><head><meta charset="utf-8"><style>body{font-family:sans-serif;display:grid;place-items:center;height:100vh;margin:0;background:linear-gradient(135deg,#6ee7f9,#a78bfa)}.card{background:#fff9;padding:32px 40px;border-radius:24px;backdrop-filter:blur(12px)}</style></head>\n<body><div class="card"><h1>Preview Web</h1><p>${prompt.slice(0, 60).replace(/</g, '&lt;')}</p><button onclick="this.textContent='Đã bấm!'">Bấm thử</button></div></body></html>`
      : `def xin_chao(ten: str) -> str:\n    return f"Xin chào {ten}!"\n\nprint(xin_chao("Quýt"))\n`;
    await sleep(600);
    const artifact = {
      type: isWeb ? 'web' : 'code',
      language: isWeb ? 'html' : 'python',
      title: prompt.slice(0, 52) || (isWeb ? 'Web App' : 'Code Studio'),
      code,
    };
    await this.stream(
      sid,
      { agent: 'coder', agentName: isWeb ? 'Dựng Web' : 'Code Studio', target: 'Bạn', model: 'gemini-2.5-flash' },
      'Đã dựng xong — bạn có thể xem trước và chỉnh sửa ngay ở khung Canvas bên phải.',
      alive
    );
    if (!alive()) return;
    // gắn artifact vào tin cuối
    const s = session(sid);
    const last = s.messages[s.messages.length - 1];
    if (last) last.artifact = artifact;
    this.emit({
      type: 'agent_message',
      session_id: sid,
      agent: 'coder',
      agentName: isWeb ? 'Dựng Web' : 'Code Studio',
      target: 'Bạn',
      model: 'gemini-2.5-flash',
      content: 'Mở Canvas để xem kết quả.',
      artifact,
      ts: Date.now(),
    });
  },

  // Cùng hình dạng với backend/run_log.py
  addLog(entry) {
    const all = (db.logs[this.sid] ||= []);
    const e = { ts: Date.now(), ...entry };
    if (e.kind === 'step') e.n = all.length - all.map((x) => x.kind).lastIndexOf('run');
    all.push(e);
    this.emit({ type: 'log_added', entries: [e] });
  },

  async computerUse(sid, prompt, data, alive) {
    this.addLog({ kind: 'run', title: prompt });
    const keysOn = db.config.settings.key_roles_enabled;
    const say = (agentKey, agentName, content, extra = {}) =>
      this.emit({ type: 'agent_message', session_id: sid, agent: agentKey, agentName, target: extra.target || '', model: extra.model || 'gemini-2.5-flash', indent: Boolean(extra.indent), content, ts: Date.now() });

    this.emit({ type: 'status', status: 'running', message: 'Điều phối đang tự lập quy trình...' });
    await sleep(800);
    if (!alive()) return;
    say('coord', 'Điều phối', `Kế hoạch cho: "${prompt.slice(0, 70)}"\n1. Mở Chrome\n2. Tìm thông tin\n3. Tổng hợp kết quả`, {
      target: keysOn ? 'Sub-Agent (key Gemini phụ)' : 'Sub-Agent',
    });
    this.emit({ type: 'plan_created', minimize_to_pill: db.config.settings.auto_minimize_to_pill, steps: 3 });

    const steps = [
      { msg: 'Bước 1: Chrome CDP đang đọc DOM...', action: { type: 'cdp_goto', url: 'https://www.google.com' }, desc: 'Mở trang google.com', log: 'Mở trang tìm kiếm trên Chrome', detail: { url: 'https://www.google.com' } },
      { msg: 'Bước 2: Gõ từ khoá tìm kiếm', action: { type: 'cdp_type', element_id: 5, text: prompt.slice(0, 40), press_enter: true }, desc: `Gõ "${prompt.slice(0, 40)}" và Enter`, log: `Nhập văn bản vào ô #5 (${prompt.slice(0, 40).length} ký tự)`, detail: { element_id: 5 } },
      { msg: 'Bước 3: Vision đang quan sát màn hình...', action: { type: 'cdp_read' }, desc: 'Đọc kết quả trên trang', log: 'Đọc nội dung trang kết quả', detail: { x: 0.482, y: 0.317 } },
    ];
    let remaining = data.time_limit_sec || 300;
    for (let i = 0; i < steps.length; i += 1) {
      if (!alive()) return;
      const st = steps[i];
      this.emit({ type: 'status', status: 'running', phase: i === 2 ? 'vision' : 'cdp', message: st.msg });
      remaining -= 4;
      this.emit({ type: 'timer_tick', remaining_sec: remaining, status: 'running' });
      if (i === 1 && /#quota/i.test(prompt)) {
        await this.pauseFor(this.problem('quota'));
        if (!alive()) return;
      }
      const needApproval = (data.autonomy_mode || db.config.settings.autonomy_mode) === 'approve_each' && i === 1;
      if (needApproval) {
        this.status = 'waiting_approval';
        this.emit({ type: 'approval_required', step: i + 1, action: st.action, description: st.desc });
        const decision = await new Promise((r) => (this.approvalResolver = r));
        if (!alive()) return;
        this.status = 'running';
        if (decision === 'deny') {
          this.addLog({ kind: 'step', tier: 'orange', status: 'denied', ms: 0, title: st.log, detail: st.detail });
          say('coord', 'Điều phối', 'Bạn đã từ chối bước này — dừng tác vụ.');
          return;
        }
      }
      await sleep(1100);
      if (!alive()) return;
      this.addLog({ kind: 'step', tier: needApproval ? 'orange' : 'green', status: 'ok', ms: 1100, title: st.log, detail: st.detail, thought: st.desc, result: 'Trang đã phản hồi.' });
      say('sub', `Sub-Agent ${keysOn ? '· Gemini phụ' : ''}`.trim(), `✓ ${st.desc}`, { indent: true });
    }
    await sleep(500);
    say('coord', 'Điều phối', `Hoàn tất tác vụ (preview). Kết quả: đã tìm thấy 3 nguồn liên quan tới "${prompt.slice(0, 40)}".`, { target: 'Bạn' });
  },
};

const agents = new Map();
const agentFor = (sid) => {
  if (!agents.has(sid)) agents.set(sid, Object.assign(Object.create(agentKind), { sid }));
  return agents.get(sid);
};
const liveAgents = (sid) => [...agents.values()].filter((a) => a.status !== 'idle' && (!sid || a.sid === sid));

// ---------------------------------------------------------------- API cho thanh công cụ preview
export const previewControls = {
  phoneConnected: () => db.mobile.clients.length > 0,
  togglePhone() {
    if (db.mobile.clients.length) db.mobile.clients = [];
    else db.mobile.clients = clone(fixtures.mobile.clients);
    emit({ type: 'mobile_status' });
    emit({ type: 'mobile_log', message: db.mobile.clients.length ? 'Điện thoại Pixel 8 (demo) đã kết nối.' : 'Điện thoại đã ngắt kết nối.' });
  },
  phoneSendsSkill() {
    const skill = { id: uid(), name: 'Mở Zalo và gửi lời chào', platform: 'android' };
    db.playbooks.push({ id: skill.id, title: skill.name, platform: 'android', source: 'android', keywords: [], preferred_mode: 'android', steps: ['Mở Zalo', 'Gửi lời chào'], created_at: nowSec(), updated_at: nowSec() });
    emit({ type: 'mobile_skill', device: 'Pixel 8 (demo)', skill });
  },
  phoneClipboard() {
    emit({ type: 'mobile_clipboard', device: 'Pixel 8 (demo)', text: 'Đoạn văn bản copy từ điện thoại' });
  },
  phoneVoice() {
    emit({ type: 'mobile_voice', device: 'Pixel 8 (demo)', transcript: 'Mở Chrome và tìm thời tiết Hà Nội', started: { ok: true } });
    const sid = ensureSession(db.sessions[0]?.id).id;
    agentFor(sid).start({ prompt: '[Lệnh giọng nói từ điện thoại] Mở Chrome và tìm thời tiết Hà Nội', chat_mode: 'agent', session_id: sid });
  },
  resetData() {
    window.location.reload();
  },
};
