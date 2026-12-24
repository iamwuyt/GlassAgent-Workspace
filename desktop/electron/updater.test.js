// Kiểm thử bộ tự cập nhật: node --test electron/
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');
const zlib = require('zlib');
const crypto = require('crypto');
const { Updater, parseTar, stripTopDir, applyEntries, isProtectedPath, URLS } = require('./updater');

const SHA_OLD = 'a'.repeat(40);
const SHA_NEW = 'b'.repeat(40);

function tmpdir(name) {
  return fs.mkdtempSync(path.join(os.tmpdir(), `glass-upd-${name}-`));
}

function tarHeader(name, size, type) {
  const h = Buffer.alloc(512);
  h.write(name.slice(0, 100), 0, 'utf8');
  h.write('0000644\0', 100);
  h.write('0000000\0', 108);
  h.write('0000000\0', 116);
  h.write(size.toString(8).padStart(11, '0') + '\0', 124);
  h.write('00000000000\0', 136);
  h.write('        ', 148);
  h.write(type, 156);
  h.write('ustar\0', 257);
  h.write('00', 263);
  let sum = 0;
  for (const b of h) sum += b;
  h.write(sum.toString(8).padStart(6, '0') + '\0 ', 148);
  return h;
}

function paxRecord(key, value) {
  const body = ` ${key}=${value}\n`;
  let len = Buffer.byteLength(body) + 1;
  while (String(len).length + Buffer.byteLength(body) !== len) len = String(len).length + Buffer.byteLength(body);
  return Buffer.from(`${len}${body}`);
}

function tarEntry(name, data, type = '0') {
  const pad = Buffer.alloc((512 - (data.length % 512)) % 512);
  return Buffer.concat([tarHeader(name, data.length, type), data, pad]);
}

/** Tạo tarball giống GitHub (viết bằng JS, chạy được cả Windows): pax global header chứa commit,
 *  thư mục gốc "owner-repo-sha/", pax header cho đường dẫn dài. */
function makeTarball(files, commit) {
  const top = `iamwuyt-GlassAgent-Workspace-${commit.slice(0, 7)}`;
  const parts = [tarEntry('pax_global_header', paxRecord('comment', commit), 'g'), tarEntry(`${top}/`, Buffer.alloc(0), '5')];
  for (const [rel, content] of Object.entries(files)) {
    const full = `${top}/${rel}`;
    const data = Buffer.from(content);
    if (Buffer.byteLength(full) > 100) parts.push(tarEntry('PaxHeader', paxRecord('path', full), 'x'));
    parts.push(tarEntry(full, data));
  }
  parts.push(Buffer.alloc(1024));
  return zlib.gzipSync(Buffer.concat(parts));
}

function fakeResponse(body, { status = 200, json = false } = {}) {
  const buf = Buffer.isBuffer(body) ? body : Buffer.from(json ? JSON.stringify(body) : String(body));
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: (k) => (k.toLowerCase() === 'content-length' ? String(buf.length) : null) },
    json: async () => JSON.parse(buf.toString()),
    arrayBuffer: async () => buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.length),
    body: null,
  };
}

function fakeFetch(routes) {
  const calls = [];
  const fn = async (url) => {
    calls.push(url);
    if (!(url in routes)) return fakeResponse('not found', { status: 404 });
    const r = routes[url];
    return typeof r === 'function' ? r() : r;
  };
  fn.calls = calls;
  return fn;
}

test('isProtectedPath giữ .venv, node_modules, dist và chặn đường dẫn lạ', () => {
  assert.equal(isProtectedPath('backend/.venv/Scripts/python.exe'), true);
  assert.equal(isProtectedPath('desktop/node_modules/react/index.js'), true);
  assert.equal(isProtectedPath('desktop/dist/index.html'), true);
  assert.equal(isProtectedPath('desktop/resources/backend/glass-backend.exe'), true);
  assert.equal(isProtectedPath('../evil.txt'), true);
  assert.equal(isProtectedPath('/etc/passwd'), true);
  assert.equal(isProtectedPath('backend/main.py'), false);
  assert.equal(isProtectedPath('desktop/src/App.jsx'), false);
});

test('parseTar đọc commit, đường dẫn dài và nội dung UTF-8', () => {
  const longName = `desktop/src/${'thu-muc-rat-dai/'.repeat(8)}TệpTiếngViệt.jsx`;
  const gz = makeTarball({ 'backend/main.py': 'print(1)\n', [longName]: 'xin chào' }, SHA_NEW);
  const { commit, entries } = parseTar(zlib.gunzipSync(gz));
  assert.equal(commit, SHA_NEW);
  const files = stripTopDir(entries).filter((e) => e.type === 'file');
  const byPath = Object.fromEntries(files.map((e) => [e.path, e.data.toString()]));
  assert.equal(byPath['backend/main.py'], 'print(1)\n');
  assert.equal(byPath[longName], 'xin chào');
});

test('applyEntries ghi tệp mới, bỏ qua tệp giống hệt và thư mục được bảo vệ', () => {
  const root = tmpdir('root');
  fs.mkdirSync(path.join(root, 'backend'), { recursive: true });
  fs.writeFileSync(path.join(root, 'backend', 'same.py'), 'x');
  const entries = [
    { path: 'backend/same.py', type: 'file', data: Buffer.from('x') },
    { path: 'backend/new.py', type: 'file', data: Buffer.from('y') },
    { path: 'backend/.venv/bad.txt', type: 'file', data: Buffer.from('z') },
    { path: '../outside.txt', type: 'file', data: Buffer.from('z') },
  ];
  const changed = applyEntries(root, entries);
  assert.deepEqual(changed, ['backend/new.py']);
  assert.equal(fs.existsSync(path.join(root, 'backend', '.venv', 'bad.txt')), false);
  assert.equal(fs.existsSync(path.join(root, '..', 'outside.txt')), false);
});

function makeSourceRoot() {
  const root = tmpdir('install');
  const w = (rel, c) => {
    const f = path.join(root, ...rel.split('/'));
    fs.mkdirSync(path.dirname(f), { recursive: true });
    fs.writeFileSync(f, c);
  };
  w('backend/main.py', 'old');
  w('backend/requirements.txt', 'fastapi\n');
  w('backend/.venv/keep.txt', 'venv');
  w('desktop/package.json', '{"name":"a"}');
  w('desktop/node_modules/keep.js', 'nm');
  w('.glass-update.json', JSON.stringify({ sha: SHA_OLD }));
  return root;
}

test('chế độ mã nguồn: kiểm tra, tải, chép đè, cài thư viện khi đổi, build lại, báo xong', async () => {
  const root = makeSourceRoot();
  const state = tmpdir('state');
  const gz = makeTarball(
    {
      'backend/main.py': 'new',
      'backend/requirements.txt': 'fastapi\nqrcode\n',
      'backend/.venv/keep.txt': 'HACK',
      'desktop/package.json': '{"name":"a"}',
      'desktop/src/UpdateCard.jsx': 'ui',
    },
    SHA_NEW
  );
  const fetch = fakeFetch({
    [URLS.latestCommit]: fakeResponse({ sha: SHA_NEW, commit: { message: 'Thêm nút cập nhật\n\nchi tiết', committer: { date: '2026-12-19T00:00:00Z' } } }, { json: true }),
    [URLS.compare(SHA_OLD, SHA_NEW)]: fakeResponse({ commits: [{ sha: SHA_NEW, commit: { message: 'Thêm nút cập nhật', committer: { date: '' } } }] }, { json: true }),
    [URLS.sourceTarball(SHA_NEW)]: fakeResponse(gz),
  });
  const ran = [];
  const u = new Updater({ packaged: false, root, stateDir: state, tempDir: tmpdir('t'), fetch, run: async (cmd, args) => ran.push([cmd, ...args].join(' ')), platform: 'linux' });

  const c = await u.check();
  assert.equal(c.hasUpdate, true);
  assert.equal(c.current.sha, SHA_OLD);
  assert.equal(c.changes[0].title, 'Thêm nút cập nhật');

  const phases = [];
  u.onStatus((s) => phases.push(s.phase));
  const st = await u.update();
  assert.equal(st.phase, 'done');
  assert.match(st.message, /Cập nhật xong/);
  assert.equal(fs.readFileSync(path.join(root, 'backend', 'main.py'), 'utf8'), 'new');
  assert.equal(fs.readFileSync(path.join(root, 'desktop', 'src', 'UpdateCard.jsx'), 'utf8'), 'ui');
  assert.equal(fs.readFileSync(path.join(root, 'backend', '.venv', 'keep.txt'), 'utf8'), 'venv', '.venv không bị ghi đè');
  // requirements đổi -> pip; package.json không đổi và có node_modules -> không npm install; luôn build lại
  assert.ok(ran.some((r) => r.includes('pip install')));
  assert.ok(!ran.some((r) => r.startsWith('npm install')));
  assert.ok(ran.some((r) => r === 'npm run build:vite'));
  assert.ok(phases.includes('download') && phases.includes('build'));

  // Lần mở app sau: báo "đã cập nhật xong" một lần, rồi không còn bản mới
  const u2 = new Updater({ packaged: false, root, stateDir: state, tempDir: tmpdir('t'), fetch, platform: 'linux' });
  assert.equal(u2.current().sha, SHA_NEW);
  assert.equal(u2.consumeJustUpdated().sha, SHA_NEW);
  assert.equal(u2.consumeJustUpdated(), null);
  assert.equal((await u2.check()).hasUpdate, false);
});

test('chế độ mã nguồn: gói tải về sai cấu trúc thì dừng, không ghi đè', async () => {
  const root = makeSourceRoot();
  const gz = makeTarball({ 'README.md': 'khác' }, SHA_NEW);
  const fetch = fakeFetch({
    [URLS.latestCommit]: fakeResponse({ sha: SHA_NEW, commit: { message: 'x' } }, { json: true }),
    [URLS.sourceTarball(SHA_NEW)]: fakeResponse(gz),
  });
  const u = new Updater({ packaged: false, root, stateDir: tmpdir('s'), tempDir: tmpdir('t'), fetch, run: async () => {}, platform: 'linux' });
  await assert.rejects(u.update(), /không đúng cấu trúc/);
  assert.equal(fs.readFileSync(path.join(root, 'backend', 'main.py'), 'utf8'), 'old');
  assert.equal(u.status.phase, 'error');
});

function packagedSetup(installerBytes, versionOverride = {}) {
  const appDir = tmpdir('app');
  const buildInfo = path.join(appDir, 'build-info.json');
  fs.writeFileSync(buildInfo, JSON.stringify({ sha: SHA_OLD, run: 10 }));
  const version = {
    sha: SHA_NEW,
    run: 12,
    asset: 'GlassAgent-Setup.exe',
    sha256: crypto.createHash('sha256').update(installerBytes).digest('hex'),
    message: 'Bản mới',
    ...versionOverride,
  };
  const fetch = fakeFetch({
    [URLS.releaseVersion]: fakeResponse(version, { json: true }),
    [URLS.releaseAsset('GlassAgent-Setup.exe')]: fakeResponse(installerBytes),
    [URLS.compare(SHA_OLD, SHA_NEW)]: fakeResponse({ commits: [] }, { json: true }),
  });
  return { buildInfo, fetch, state: tmpdir('state'), temp: tmpdir('temp') };
}

test('bản .exe: tải bộ cài, kiểm SHA-256, sẵn sàng cài khi tắt app', async () => {
  const bytes = Buffer.from('MZ fake installer');
  const s = packagedSetup(bytes);
  const u = new Updater({ packaged: true, root: '', stateDir: s.state, tempDir: s.temp, buildInfoFile: s.buildInfo, fetch: s.fetch });
  const c = await u.check();
  assert.equal(c.hasUpdate, true);
  assert.equal(c.current.run, 10);
  const st = await u.update();
  assert.equal(st.phase, 'ready');
  const pending = u.pendingInstaller();
  assert.ok(pending && fs.readFileSync(pending.file).equals(bytes));

  // Sau khi cài: build-info mới -> báo cập nhật xong
  fs.writeFileSync(s.buildInfo, JSON.stringify({ sha: SHA_NEW, run: 12 }));
  const u2 = new Updater({ packaged: true, root: '', stateDir: s.state, tempDir: s.temp, buildInfoFile: s.buildInfo, fetch: s.fetch });
  assert.equal(u2.consumeJustUpdated().run, 12);
  assert.equal((await u2.check()).hasUpdate, false);
});

test('bản .exe: Windows chặn bộ cài thì giữ lại để thử tiếp, chạy được mới bỏ', async () => {
  const s = packagedSetup(Buffer.from('MZ ok'));
  const results = [
    () => { throw new Error('spawn UNKNOWN'); },
    () => ({ pid: undefined, on() {}, unref() {} }),
    () => ({ pid: 42, on() {}, unref() {} }),
  ];
  const calls = [];
  const spawn = (file, args) => { calls.push([file, args]); return results[calls.length - 1](); };
  const u = new Updater({ packaged: true, root: '', stateDir: s.state, tempDir: s.temp, buildInfoFile: s.buildInfo, fetch: s.fetch, spawn });
  await u.update();
  for (let i = 0; i < 2; i += 1) {
    assert.equal(u.launchPendingInstaller(), false);
    assert.equal(u.status.phase, 'blocked');
    assert.ok(u.pendingInstaller());
  }
  assert.equal(u.launchPendingInstaller(), true);
  assert.equal(u.pendingInstaller(), null);
  assert.equal(u.launchPendingInstaller(), false); // lúc app tắt hẳn: không chạy bộ cài lần hai
  assert.equal(calls.length, 3);
  assert.deepEqual(calls[2][1], ['/S', '--updated', '--force-run']);
});

test('bản .exe: tệp tải về sai SHA-256 thì báo lỗi, không cài', async () => {
  const s = packagedSetup(Buffer.from('MZ ok'), { sha256: 'f'.repeat(64) });
  const u = new Updater({ packaged: true, root: '', stateDir: s.state, tempDir: s.temp, buildInfoFile: s.buildInfo, fetch: s.fetch });
  await assert.rejects(u.update(), /SHA-256/);
  assert.equal(u.pendingInstaller(), null);
});

test('bản .exe: chưa có bản phát hành thì báo dễ hiểu', async () => {
  const s = packagedSetup(Buffer.from('x'));
  const u = new Updater({ packaged: true, root: '', stateDir: s.state, tempDir: s.temp, buildInfoFile: s.buildInfo, fetch: fakeFetch({}) });
  await assert.rejects(u.check(), /Chưa có bản cài mới/);
});

test('API GitHub bị giới hạn thì lấy mã commit qua giao thức git', async () => {
  const root = makeSourceRoot();
  const refs = `001e# service=git-upload-pack\n0000015a${SHA_NEW} HEAD\0multi_ack\n003f${SHA_NEW} refs/heads/main\n0000`;
  const fetch = fakeFetch({
    [URLS.latestCommit]: fakeResponse('rate limited', { status: 403 }),
    [URLS.gitRefs]: fakeResponse(refs),
  });
  const u = new Updater({ packaged: false, root, stateDir: tmpdir('s'), tempDir: tmpdir('t'), fetch, platform: 'linux' });
  const c = await u.check();
  assert.equal(c.latest.sha, SHA_NEW);
  assert.equal(c.hasUpdate, true);
});

test('tarball thật của repo trên GitHub đọc được (bỏ qua nếu không có mạng)', { skip: !process.env.GLASS_UPDATE_NET }, async () => {
  const res = await fetch(URLS.sourceTarball('main'));
  const { commit, entries } = parseTar(zlib.gunzipSync(Buffer.from(await res.arrayBuffer())));
  assert.match(commit, /^[0-9a-f]{40}$/);
  const files = stripTopDir(entries).map((e) => e.path);
  assert.ok(files.includes('backend/main.py'));
  assert.ok(files.includes('desktop/package.json'));
});
