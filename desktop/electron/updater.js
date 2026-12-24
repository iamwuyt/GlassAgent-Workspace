// Tự cập nhật GlassAgent từ GitHub (tab Cài đặt > Cập nhật).
//
// Hai cách chạy app, hai cách cập nhật:
//  - Bản cài .exe (app.isPackaged): CI đóng gói bộ cài mới mỗi lần nhánh main đổi và đăng lên bản phát hành
//    "latest-pc" kèm version.json. App tải bộ cài, kiểm tra SHA-256, rồi khi tắt app sẽ chạy bộ cài ở chế độ
//    im lặng (/S) và tự mở lại app khi cài xong.
//  - Chạy từ mã nguồn (start-dev.bat / cap-nhat-nhanh.bat): tải mã nguồn mới nhất của nhánh main (tar.gz),
//    chép đè lên thư mục cài đặt (giữ .venv, node_modules), cài thêm thư viện nếu requirements.txt /
//    package.json đổi, build lại giao diện. Tắt và mở lại app là dùng bản mới.
// Dữ liệu người dùng (%APPDATA%\GlassAgent: key API, lịch sử chat, cài đặt) không bị đụng tới.

const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const crypto = require('crypto');
const { spawn } = require('child_process');

const REPO = 'iamwuyt/GlassAgent-Workspace';
const BRANCH = 'main';
const RELEASE_TAG = 'latest-pc';
const URLS = {
  latestCommit: `https://api.github.com/repos/${REPO}/commits/${BRANCH}`,
  compare: (from, to) => `https://api.github.com/repos/${REPO}/compare/${from}...${to}`,
  sourceTarball: (ref) => `https://codeload.github.com/${REPO}/tar.gz/${ref}`,
  gitRefs: `https://github.com/${REPO}.git/info/refs?service=git-upload-pack`,
  releaseVersion: `https://github.com/${REPO}/releases/download/${RELEASE_TAG}/version.json`,
  releaseAsset: (name) => `https://github.com/${REPO}/releases/download/${RELEASE_TAG}/${encodeURIComponent(name)}`,
};

// Không bao giờ ghi đè những thư mục này khi cập nhật từ mã nguồn.
const PROTECTED_PREFIXES = [
  '.git/',
  'backend/.venv/',
  'backend/build_pyi/',
  'desktop/node_modules/',
  'desktop/dist/',
  'desktop/dist-electron/',
  'desktop/resources/',
];

function isProtectedPath(rel) {
  const p = String(rel || '').replace(/\\/g, '/').replace(/^\.\//, '');
  if (!p || p.startsWith('/') || p.split('/').includes('..')) return true; // đường dẫn lạ: bỏ qua cho an toàn
  return PROTECTED_PREFIXES.some((pre) => p === pre.slice(0, -1) || p.startsWith(pre));
}

// ---------- Đọc tar (đủ cho tarball của GitHub: ustar + pax header) ----------
function parseOctal(buf) {
  const s = buf.toString('ascii').replace(/\0.*$/, '').trim();
  return s ? parseInt(s, 8) : 0;
}

function parsePax(buf) {
  const out = {};
  let i = 0;
  while (i < buf.length) {
    const sp = buf.indexOf(0x20, i);
    if (sp < 0) break;
    const len = parseInt(buf.toString('utf8', i, sp), 10);
    if (!len) break;
    const rec = buf.toString('utf8', sp + 1, i + len - 1); // bỏ "\n" cuối
    const eq = rec.indexOf('=');
    if (eq > 0) out[rec.slice(0, eq)] = rec.slice(eq + 1);
    i += len;
  }
  return out;
}

/** Trả về { commit, entries: [{ path, type: 'file'|'dir', data }] } từ dữ liệu .tar (đã giải nén gzip). */
function parseTar(tar) {
  const entries = [];
  let commit = '';
  let nextPath = null;
  let off = 0;
  while (off + 512 <= tar.length) {
    const h = tar.subarray(off, off + 512);
    if (h.every((b) => b === 0)) break;
    const size = parseOctal(h.subarray(124, 136));
    const type = String.fromCharCode(h[156] || 0x30);
    const name = h.toString('utf8', 0, 100).replace(/\0.*$/s, '');
    const prefix = h.toString('utf8', 345, 500).replace(/\0.*$/s, '');
    const body = tar.subarray(off + 512, off + 512 + size);
    off += 512 + Math.ceil(size / 512) * 512;
    if (type === 'g') {
      const pax = parsePax(body);
      if (pax.comment && /^[0-9a-f]{40}$/.test(pax.comment)) commit = pax.comment;
      continue;
    }
    if (type === 'x') {
      const pax = parsePax(body);
      if (pax.path) nextPath = pax.path;
      continue;
    }
    if (type === 'L') {
      nextPath = body.toString('utf8').replace(/\0.*$/s, '');
      continue;
    }
    const full = nextPath || (prefix ? `${prefix}/${name}` : name);
    nextPath = null;
    if (type === '0' || type === '\0' || type === '7') entries.push({ path: full, type: 'file', data: Buffer.from(body) });
    else if (type === '5') entries.push({ path: full, type: 'dir' });
    // symlink / hardlink: bỏ qua
  }
  return { commit, entries };
}

/** Bỏ thư mục gốc "iamwuyt-GlassAgent-Workspace-<sha>/" của tarball GitHub. */
function stripTopDir(entries) {
  return entries
    .map((e) => {
      const i = e.path.indexOf('/');
      return { ...e, path: i >= 0 ? e.path.slice(i + 1) : '' };
    })
    .filter((e) => e.path && e.path !== '/');
}

/** Chép các tệp trong tarball vào thư mục root. Trả về danh sách tệp đã đổi. */
function applyEntries(root, entries) {
  const changed = [];
  for (const e of entries) {
    const rel = e.path.replace(/\/$/, '');
    if (!rel || isProtectedPath(rel)) continue;
    const dest = path.join(root, ...rel.split('/'));
    if (!path.resolve(dest).startsWith(path.resolve(root) + path.sep)) continue;
    if (e.type === 'dir') {
      fs.mkdirSync(dest, { recursive: true });
      continue;
    }
    let same = false;
    try {
      same = fs.readFileSync(dest).equals(e.data);
    } catch (_) {}
    if (same) continue;
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    const tmp = `${dest}.glass-update-tmp`;
    fs.writeFileSync(tmp, e.data);
    fs.renameSync(tmp, dest);
    changed.push(rel);
  }
  return changed;
}

function shortSha(sha) {
  return sha ? String(sha).slice(0, 7) : '';
}

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf-8'));
  } catch (_) {
    return null;
  }
}

function writeJson(file, data) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(data, null, 2), 'utf-8');
}

/** Đọc mã commit của thư mục .git (nếu người dùng clone repo bằng git). */
function readGitHead(root) {
  try {
    const head = fs.readFileSync(path.join(root, '.git', 'HEAD'), 'utf-8').trim();
    if (/^[0-9a-f]{40}$/.test(head)) return head;
    const m = head.match(/^ref: (.+)$/);
    if (!m) return '';
    const refFile = path.join(root, '.git', ...m[1].split('/'));
    if (fs.existsSync(refFile)) return fs.readFileSync(refFile, 'utf-8').trim();
    const packed = fs.readFileSync(path.join(root, '.git', 'packed-refs'), 'utf-8');
    const line = packed.split('\n').find((l) => l.endsWith(` ${m[1]}`));
    return line ? line.split(' ')[0] : '';
  } catch (_) {
    return '';
  }
}

function sha256(buf) {
  return crypto.createHash('sha256').update(buf).digest('hex');
}

function runCmd(cmd, args, opts, onLine) {
  return new Promise((resolve, reject) => {
    let tail = '';
    const p = spawn(cmd, args, { windowsHide: true, ...opts });
    const feed = (d) => {
      const s = d.toString();
      tail = (tail + s).slice(-4000);
      s.split(/\r?\n/).filter(Boolean).forEach((l) => onLine && onLine(l));
    };
    p.stdout && p.stdout.on('data', feed);
    p.stderr && p.stderr.on('data', feed);
    p.on('error', reject);
    p.on('exit', (code) => (code === 0 ? resolve() : reject(new Error(`${cmd} ${args.join(' ')} lỗi (mã ${code}): ${tail.slice(-600)}`))));
  });
}

class Updater {
  /**
   * @param {object} o
   * @param {boolean} o.packaged  app.isPackaged
   * @param {string}  o.root      thư mục gốc mã nguồn (chế độ mã nguồn)
   * @param {string}  o.stateDir  thư mục lưu trạng thái cập nhật (userData)
   * @param {string}  o.tempDir   thư mục tạm để tải bộ cài
   * @param {string}  o.buildInfoFile  electron/build-info.json (CI ghi khi đóng gói)
   * @param {Function} [o.fetch]  để test
   * @param {Function} [o.run]    chạy lệnh (để test)
   * @param {Function} [o.spawn]  chạy bộ cài (để test)
   */
  constructor(o) {
    this.packaged = !!o.packaged;
    this.root = o.root;
    this.stateFile = path.join(o.stateDir, 'update-state.json');
    this.tempDir = o.tempDir;
    this.buildInfoFile = o.buildInfoFile;
    this.fetch = o.fetch || ((...a) => fetch(...a));
    this.run = o.run || runCmd;
    this.spawn = o.spawn || spawn;
    this.platform = o.platform || process.platform;
    this.busy = false;
    this.status = { phase: 'idle', message: '', percent: 0 };
    this.listeners = new Set();
  }

  onStatus(fn) {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  setStatus(patch) {
    this.status = { ...this.status, ...patch };
    this.listeners.forEach((fn) => {
      try {
        fn(this.status);
      } catch (_) {}
    });
  }

  state() {
    return readJson(this.stateFile) || {};
  }

  saveState(patch) {
    const next = { ...this.state(), ...patch };
    writeJson(this.stateFile, next);
    return next;
  }

  /** Phiên bản đang chạy. */
  current() {
    if (this.packaged) {
      const bi = readJson(this.buildInfoFile) || {};
      return { mode: 'packaged', sha: bi.sha || '', run: bi.run || 0, builtAt: bi.builtAt || '', message: bi.message || '' };
    }
    const marker = readJson(path.join(this.root, '.glass-update.json')) || {};
    const sha = marker.sha || readGitHead(this.root);
    return { mode: 'source', sha, run: 0, builtAt: marker.appliedAt || '', message: marker.message || '', root: this.root };
  }

  async getJson(url) {
    const res = await this.fetch(url, {
      headers: { Accept: 'application/vnd.github+json', 'User-Agent': 'GlassAgent-Updater' },
      redirect: 'follow',
      cache: 'no-store',
    });
    if (!res.ok) {
      if (res.status === 404 && url.includes('/releases/')) {
        throw new Error('Chưa có bản cài mới trên GitHub (bản phát hành latest-pc chưa được tạo). Hãy thử lại sau vài phút.');
      }
      if (res.status === 403) throw new Error('GitHub tạm giới hạn số lần hỏi (60 lần/giờ). Hãy thử lại sau ít phút.');
      throw new Error(`GitHub trả lỗi ${res.status} khi tải ${url}`);
    }
    return res.json();
  }

  async getBuffer(url, onProgress) {
    const res = await this.fetch(url, { headers: { 'User-Agent': 'GlassAgent-Updater' }, redirect: 'follow', cache: 'no-store' });
    if (!res.ok) throw new Error(`Tải thất bại (${res.status}): ${url}`);
    const total = Number(res.headers.get('content-length')) || 0;
    if (!res.body || typeof res.body.getReader !== 'function') return Buffer.from(await res.arrayBuffer());
    const reader = res.body.getReader();
    const chunks = [];
    let got = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(Buffer.from(value));
      got += value.length;
      if (onProgress) onProgress(got, total);
    }
    return Buffer.concat(chunks);
  }

  async latestShaFromGit() {
    const res = await this.fetch(URLS.gitRefs, { headers: { 'User-Agent': 'git/2.45 GlassAgent-Updater' }, cache: 'no-store' });
    if (!res.ok) throw new Error(`git refs ${res.status}`);
    const text = Buffer.from(await res.arrayBuffer()).toString('utf8');
    const m = text.match(new RegExp(`([0-9a-f]{40}) refs/heads/${BRANCH}(?:\\s|\\0|$)`));
    return m ? m[1] : '';
  }

  /** Hỏi GitHub bản mới nhất. Trả về { current, latest, hasUpdate, changes[] }. */
  async check() {
    const current = this.current();
    let latest;
    if (this.packaged) {
      const v = await this.getJson(URLS.releaseVersion);
      latest = { sha: v.sha, run: Number(v.run) || 0, builtAt: v.builtAt || '', message: v.message || '', asset: v.asset, sha256: v.sha256, size: v.size || 0 };
    } else {
      try {
        const c = await this.getJson(URLS.latestCommit);
        latest = { sha: c.sha, run: 0, builtAt: c.commit?.committer?.date || '', message: c.commit?.message || '' };
      } catch (e) {
        // API GitHub giới hạn 60 lần/giờ cho mỗi IP: đọc mã commit qua giao thức git (không bị giới hạn).
        const sha = await this.latestShaFromGit().catch(() => '');
        if (!sha) throw e;
        latest = { sha, run: 0, builtAt: '', message: '' };
      }
    }
    let hasUpdate;
    if (this.packaged && current.run && latest.run) hasUpdate = latest.run > current.run;
    else hasUpdate = !current.sha || current.sha !== latest.sha;

    let changes = [];
    if (hasUpdate && current.sha && latest.sha) {
      try {
        const cmp = await this.getJson(URLS.compare(current.sha, latest.sha));
        changes = (cmp.commits || [])
          .map((c) => ({ sha: shortSha(c.sha), title: String(c.commit?.message || '').split('\n')[0], date: c.commit?.committer?.date || '' }))
          .reverse()
          .slice(0, 30);
      } catch (_) {}
    }
    if (!changes.length && hasUpdate && latest.message) {
      changes = [{ sha: shortSha(latest.sha), title: latest.message.split('\n')[0], date: latest.builtAt }];
    }
    const result = { current, latest, hasUpdate, changes, pending: this.pendingInstaller(), checkedAt: new Date().toISOString() };
    this.lastCheck = result;
    return result;
  }

  pendingInstaller() {
    const st = this.state();
    if (!this.packaged || !st.pendingInstaller) return null;
    if (!fs.existsSync(st.pendingInstaller)) return null;
    return { file: st.pendingInstaller, sha: st.pendingSha || '', run: st.pendingRun || 0 };
  }

  /** Tải và áp dụng bản mới. */
  async update() {
    if (this.busy) throw new Error('Đang cập nhật, vui lòng chờ.');
    this.busy = true;
    try {
      const info = this.lastCheck && this.lastCheck.latest ? this.lastCheck : await this.check();
      if (!info.hasUpdate) {
        this.setStatus({ phase: 'uptodate', message: 'Bạn đang dùng bản mới nhất.', percent: 100 });
        return this.status;
      }
      return this.packaged ? await this.updatePackaged(info.latest) : await this.updateSource(info.latest);
    } catch (e) {
      this.setStatus({ phase: 'error', message: e.message || String(e) });
      throw e;
    } finally {
      this.busy = false;
    }
  }

  async updatePackaged(latest) {
    if (!latest.asset) throw new Error('version.json thiếu tên bộ cài.');
    this.setStatus({ phase: 'download', message: 'Đang tải bộ cài mới…', percent: 0 });
    const buf = await this.getBuffer(URLS.releaseAsset(latest.asset), (got, total) => {
      const percent = total ? Math.round((got / total) * 100) : 0;
      this.setStatus({ percent, message: `Đang tải bộ cài mới… ${(got / 1048576).toFixed(1)} MB${total ? ` / ${(total / 1048576).toFixed(1)} MB` : ''}` });
    });
    this.setStatus({ phase: 'verify', message: 'Đang kiểm tra tệp tải về…', percent: 100 });
    if (latest.sha256 && sha256(buf) !== String(latest.sha256).toLowerCase()) {
      throw new Error('Tệp tải về bị lỗi (sai mã SHA-256). Hãy bấm Cập nhật lại.');
    }
    const dir = path.join(this.tempDir, 'glassagent-update');
    fs.mkdirSync(dir, { recursive: true });
    const file = path.join(dir, 'GlassAgent-Setup.exe');
    fs.writeFileSync(file, buf);
    this.saveState({ pendingInstaller: file, pendingSha: latest.sha, pendingRun: latest.run, expectSha: latest.sha, expectRun: latest.run });
    this.setStatus({
      phase: 'ready',
      percent: 100,
      message: 'Đã tải xong bản mới. Bấm "Khởi động lại để cài" (hoặc tự tắt app): bản mới sẽ cài trong khoảng 20 giây rồi tự mở lại. Nếu Windows báo "This content is blocked", bấm Unblock rồi mở lại app.',
    });
    return this.status;
  }

  /**
   * Chạy bộ cài im lặng nếu đã tải xong. Trả về true nếu bộ cài đã chạy.
   * Windows có thể chặn bộ cài vì là tệp mới: khi đó giữ nguyên bộ cài đã tải để thử lại, app vẫn ở bản cũ.
   */
  launchPendingInstaller() {
    const p = this.pendingInstaller();
    if (!p) return false;
    let started = false;
    try {
      const child = this.spawn(p.file, ['/S', '--updated', '--force-run'], { detached: true, stdio: 'ignore', windowsHide: true });
      child.on('error', () => {}); // lỗi báo sau: đã nhận ra nhờ không có pid
      started = !!child.pid;
      if (started) child.unref();
    } catch (_) {}
    if (started) {
      this.saveState({ pendingInstaller: '', installStartedAt: new Date().toISOString() });
      return true;
    }
    this.setStatus({
      phase: 'blocked',
      message: 'Windows đang chặn bộ cài nên app vẫn ở bản cũ. Bấm Unblock trên thông báo của Windows Security, rồi bấm "Thử cài lại". Không cần tải lại.',
    });
    return false;
  }

  async updateSource(latest) {
    const root = this.root;
    if (!root || !fs.existsSync(path.join(root, 'backend')) || !fs.existsSync(path.join(root, 'desktop'))) {
      throw new Error(`Không tìm thấy thư mục mã nguồn GlassAgent (${root}).`);
    }
    const ref = latest.sha || BRANCH;
    this.setStatus({ phase: 'download', message: 'Đang tải mã nguồn mới nhất từ GitHub…', percent: 0 });
    const gz = await this.getBuffer(URLS.sourceTarball(ref), (got) => {
      this.setStatus({ message: `Đang tải mã nguồn mới nhất từ GitHub… ${(got / 1048576).toFixed(1)} MB` });
    });
    this.setStatus({ phase: 'extract', message: 'Đang giải nén…', percent: 30 });
    const { commit, entries } = parseTar(zlib.gunzipSync(gz));
    const files = stripTopDir(entries);
    if (!files.some((e) => e.path === 'backend/main.py') || !files.some((e) => e.path === 'desktop/package.json')) {
      throw new Error('Gói tải về không đúng cấu trúc GlassAgent, đã dừng (chưa ghi đè gì).');
    }

    const reqFile = path.join(root, 'backend', 'requirements.txt');
    const pkgFile = path.join(root, 'desktop', 'package.json');
    const readOr = (f) => {
      try {
        return fs.readFileSync(f);
      } catch (_) {
        return Buffer.alloc(0);
      }
    };
    const oldReq = readOr(reqFile);
    const oldPkg = readOr(pkgFile);

    this.setStatus({ phase: 'apply', message: 'Đang chép tệp mới (giữ nguyên dữ liệu, key API)…', percent: 45 });
    const changed = applyEntries(root, files);
    const sha = commit || latest.sha;
    writeJson(path.join(root, '.glass-update.json'), {
      sha,
      message: String(latest.message || '').split('\n')[0],
      appliedAt: new Date().toISOString(),
      changedFiles: changed.length,
    });

    const isWin = this.platform === 'win32';
    const onLine = (l) => this.setStatus({ message: l.slice(0, 180) });
    if (!readOr(reqFile).equals(oldReq)) {
      const venvPy = path.join(root, 'backend', '.venv', isWin ? 'Scripts' : 'bin', isWin ? 'python.exe' : 'python');
      const py = fs.existsSync(venvPy) ? venvPy : isWin ? 'python' : 'python3';
      this.setStatus({ phase: 'deps', message: 'Đang cài thư viện Python mới…', percent: 55 });
      await this.run(py, ['-m', 'pip', 'install', '-q', '-r', 'requirements.txt'], { cwd: path.join(root, 'backend') }, onLine);
    }
    const npm = isWin ? 'npm.cmd' : 'npm';
    const desktop = path.join(root, 'desktop');
    if (!readOr(pkgFile).equals(oldPkg) || !fs.existsSync(path.join(desktop, 'node_modules'))) {
      this.setStatus({ phase: 'deps', message: 'Đang cài thư viện giao diện mới (npm install)…', percent: 65 });
      await this.run(npm, ['install', '--no-audit', '--no-fund'], { cwd: desktop, shell: isWin }, onLine);
    }
    this.setStatus({ phase: 'build', message: 'Đang build lại giao diện…', percent: 80 });
    await this.run(npm, ['run', 'build:vite'], { cwd: desktop, shell: isWin }, onLine);

    this.saveState({ expectSha: sha });
    this.setStatus({
      phase: 'done',
      percent: 100,
      message: `Cập nhật xong (${changed.length} tệp đổi, bản ${shortSha(sha)}). Tắt và mở lại GlassAgent (hoặc bấm "Khởi động lại") để dùng bản mới.`,
      changedFiles: changed.length,
    });
    if (this.lastCheck) this.lastCheck = { ...this.lastCheck, hasUpdate: false };
    return this.status;
  }

  /** Lúc mở app: nếu vừa cập nhật xong thì trả về thông báo (và xoá cờ). */
  consumeJustUpdated() {
    const st = this.state();
    if (!st.expectSha) return null;
    const cur = this.current();
    const ok = (st.expectRun && cur.run && cur.run >= st.expectRun) || cur.sha === st.expectSha;
    if (!ok) return null;
    this.saveState({ expectSha: '', expectRun: 0, pendingInstaller: '', lastUpdatedAt: new Date().toISOString() });
    return { sha: cur.sha, run: cur.run, message: cur.message };
  }
}

module.exports = { Updater, parseTar, stripTopDir, applyEntries, isProtectedPath, parsePax, readGitHead, URLS, RELEASE_TAG };
