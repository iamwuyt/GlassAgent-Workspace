const { app, BrowserWindow, ipcMain, globalShortcut, screen, dialog, shell, nativeTheme, Notification, Tray, Menu, nativeImage } = require('electron');
const path = require('path');
const fs = require('fs');
const http = require('http');
const { spawn } = require('child_process');
const crypto = require('crypto');
const os = require('os');
const { Updater } = require('./updater');
const pill = require('./pill');
const hotkey = require('./hotkey');
const { nextDelay } = require('./backendGuard');

const WIN_BUILD = process.platform === 'win32' ? Number((os.release().split('.')[2]) || 0) : 0;
// Nền kính mờ của Windows (bảng ở khay dùng) chỉ có từ Windows 11 22H2 (build 22621).
const SUPPORTS_MATERIAL = process.platform === 'win32' && WIN_BUILD >= 22621;
let userAlwaysOnTop = false; // user's own setting, restored after the mini-bar

let mainWindow = null;
let splashWindow = null;
let splashShownAt = 0;
let backendProcess = null;
let isPillMode = false;
let savedFullBounds = { width: 1260, height: 820 };

const BACKEND_HOST = '127.0.0.1';
const BACKEND_PORT = 8765;
let backendAuthToken = '';
let quitting = false; // đang tắt app hoặc cập nhật: phần nền tắt là đúng ý, không bật lại
const restarts = [];

function getAuthTokenFilePath() {
  const base = process.env.APPDATA || path.join(app.getPath('home'), '.config');
  const dir = path.join(base, 'GlassAgent');
  try { fs.mkdirSync(dir, { recursive: true }); } catch (_) {}
  return path.join(dir, '.auth_token');
}

function initAuthToken(reuseExisting = false) {
  const tokFile = getAuthTokenFilePath();
  if (reuseExisting) {
    try {
      if (fs.existsSync(tokFile)) {
        const existing = fs.readFileSync(tokFile, 'utf-8').trim();
        if (existing.length >= 16) {
          backendAuthToken = existing;
          return backendAuthToken;
        }
      }
    } catch (_) {}
  }
  backendAuthToken = crypto.randomBytes(32).toString('hex');
  try {
    fs.writeFileSync(tokFile, backendAuthToken, { encoding: 'utf-8', mode: 0o600 });
  } catch (_) {}
  return backendAuthToken;
}

function checkBackendHealth() {
  return new Promise((resolve) => {
    const req = http.get(
      {
        hostname: BACKEND_HOST,
        port: BACKEND_PORT,
        path: '/api/health',
        timeout: 1200,
      },
      (res) => {
        res.resume();
        resolve(res.statusCode === 200);
      }
    );
    req.on('error', () => resolve(false));
    req.on('timeout', () => {
      req.destroy();
      resolve(false);
    });
  });
}

function findBundledBackendExe() {
  const candidates = [
    path.resolve(process.resourcesPath || '', 'backend', 'glass-backend.exe'),
    path.resolve(__dirname, '..', 'resources', 'backend', 'glass-backend.exe'),
  ];
  for (const exePath of candidates) {
    if (fs.existsSync(exePath)) {
      return exePath;
    }
  }
  return null;
}

function findBackendDir() {
  const candidates = [
    path.resolve(__dirname, '..', '..', 'backend'),
    path.resolve(process.resourcesPath || '', 'backend'),
    path.resolve(app.getAppPath(), '..', 'backend'),
  ];
  for (const dir of candidates) {
    if (fs.existsSync(path.join(dir, 'main.py'))) {
      return dir;
    }
  }
  return null;
}

async function ensureBackendRunning() {
  let alreadyUp = await checkBackendHealth();
  if (!alreadyUp) {
    // If launched via start-dev.bat or backend is warming up slowly, wait briefly before creating a new token
    const tokFile = getAuthTokenFilePath();
    let recentToken = false;
    try {
      if (fs.existsSync(tokFile)) {
        const ageMs = Date.now() - fs.statSync(tokFile).mtimeMs;
        recentToken = ageMs < 20000;
      }
    } catch (_) {}
    if (process.env.VITE_DEV_SERVER_URL || recentToken) {
      for (let w = 0; w < 12; w += 1) {
        await new Promise((r) => setTimeout(r, 350));
        if (await checkBackendHealth()) {
          alreadyUp = true;
          break;
        }
      }
    }
  }
  if (alreadyUp) {
    initAuthToken(true);
    return true;
  }
  initAuthToken(false);
  return spawnBackend();
}

/** Bật phần nền Python với token đang dùng, chờ tới khi nó trả lời. */
async function spawnBackend() {
  const env = { ...process.env, GLASS_AUTH_TOKEN: backendAuthToken, PYTHONIOENCODING: 'utf-8' };
  const bundledExe = findBundledBackendExe();
  let command = bundledExe;
  let args = [];
  let cwd = bundledExe && path.dirname(bundledExe);
  if (!bundledExe) {
    cwd = findBackendDir();
    if (!cwd) return false;
    const venvPy = path.join(cwd, '.venv', process.platform === 'win32' ? 'Scripts' : 'bin', process.platform === 'win32' ? 'python.exe' : 'python');
    command = fs.existsSync(venvPy) ? venvPy : process.platform === 'win32' ? 'python' : 'python3';
    args = ['-m', 'uvicorn', 'main:app', '--host', BACKEND_HOST, '--port', String(BACKEND_PORT)];
  }
  let child;
  try {
    child = spawn(command, args, { cwd, env, windowsHide: true, stdio: 'ignore' });
  } catch (_) {
    return false;
  }
  backendProcess = child;
  let answered = false;
  const gone = () => {
    if (backendProcess !== child) return;
    backendProcess = null;
    if (answered) reviveBackend(); // chưa từng chạy được thì báo lỗi như thường, bật lại cũng vô ích
  };
  child.on('error', gone);
  child.on('exit', gone);

  // glass-backend.exe is a PyInstaller one-file build: the first start unpacks ~40 MB and antivirus
  // scanners can slow that down a lot on Windows 10 -> wait up to ~30 s before declaring failure.
  for (let i = 0; i < 100; i += 1) {
    await new Promise((r) => setTimeout(r, 300));
    if (await checkBackendHealth()) {
      answered = true;
      return true;
    }
    if (!backendProcess && i > 10) break; // process exited early: no point waiting
  }
  return false;
}

/** Phần nền đang chạy mà tự tắt: bật lại cùng token nên cửa sổ tự nối lại, không phải mở lại app. */
function reviveBackend() {
  if (quitting) return;
  const wait = nextDelay(restarts, Date.now());
  const wasBusy = trayState.running;
  if (wait === null) {
    notifyUser({ title: 'Lumi không bật lại được', body: 'Phần nền tắt nhiều lần liền. Bạn hãy đóng và mở lại GlassAgent.' });
    return;
  }
  restarts.push(Date.now());
  setTimeout(async () => {
    if (quitting) return;
    if (!(await spawnBackend())) { reviveBackend(); return; }
    if (wasBusy) notifyUser({ title: 'Việc đang chạy bị ngắt', body: 'Phần nền vừa tắt và đã tự bật lại. Bạn hãy chạy lại việc đó.' });
  }, wait);
}

function stopSpawnedBackend() {
  if (!backendProcess || backendProcess.killed) return;
  try {
    if (process.platform === 'win32') {
      spawn('taskkill', ['/pid', String(backendProcess.pid), '/f', '/t'], {
        windowsHide: true,
        stdio: 'ignore',
      });
    } else {
      backendProcess.kill('SIGTERM');
    }
  } catch (_) {
    // Ignore cleanup errors on exit
  }
  backendProcess = null;
}

function postBackend(route) {
  const req = http.request(
    {
      hostname: BACKEND_HOST,
      port: BACKEND_PORT,
      path: route,
      method: 'POST',
      headers: backendAuthToken ? { 'X-Glass-Token': backendAuthToken } : {},
      timeout: 2000,
    },
    (res) => res.resume()
  );
  req.on('error', () => {});
  req.end();
}

const triggerBackendKillSwitch = () => postBackend('/api/agent/stop');

// ---------- Icon ở khay hệ thống ----------
let tray = null; // giữ tham chiếu, nếu không icon biến mất khi dọn bộ nhớ
let trayState = { text: 'Lumi đang rảnh', running: false, paused: false, canPause: false, mood: null, lan: '', look: 'light', eyes: 'auto' };

function showMainWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function refreshTray() {
  if (!tray) return;
  const { text, running, paused, canPause } = trayState;
  tray.setToolTip(`GlassAgent · ${text}`);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: text, enabled: false },
    { type: 'separator' },
    { label: 'Mở GlassAgent', click: showMainWindow },
    { label: 'Ẩn xuống khay', click: () => mainWindow?.hide() },
    { type: 'separator' },
    { label: paused ? 'Tiếp tục' : 'Tạm dừng', enabled: paused || canPause, click: () => postBackend(paused ? '/api/agent/resume' : '/api/agent/pause') },
    { label: 'Dừng ngay', enabled: running, click: triggerBackendKillSwitch },
    { type: 'separator' },
    { label: 'Thoát', click: () => app.quit() },
  ]));
}

function createTray() {
  const icon = nativeImage.createFromPath(path.join(__dirname, process.platform === 'win32' ? 'icon.ico' : 'icon.png'));
  try {
    tray = new Tray(process.platform === 'win32' ? icon : icon.resize({ width: 22, height: 22 }));
  } catch (_) {
    return; // máy không có khay hệ thống thì bỏ qua
  }
  tray.on('click', toggleTrayPanel);
  tray.on('double-click', showMainWindow);
  refreshTray();
}

// Bấm trái vào icon mở bảng kính nhỏ có Lumi; bấm phải vẫn là menu chữ của Windows.
let trayPanel = null;
let trayPanelHiddenAt = 0;
const TRAY_PANEL = { width: 312, height: 184 };

function trayPanelState() {
  return { ...trayState, version: app.getVersion(), acrylic: SUPPORTS_MATERIAL };
}

function toggleTrayPanel() {
  // Bấm vào icon khi bảng đang mở: bảng mất tiêu điểm và ẩn trước, cú bấm này chỉ để đóng.
  if (trayPanel?.isVisible() || Date.now() - trayPanelHiddenAt < 250) {
    trayPanel?.hide();
    return;
  }
  if (!trayPanel) {
    trayPanel = new BrowserWindow({
      ...TRAY_PANEL, show: false, frame: false, resizable: false, movable: false, minimizable: false, maximizable: false, skipTaskbar: true,
      alwaysOnTop: true, transparent: !SUPPORTS_MATERIAL, backgroundColor: '#00000000',
      webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false },
    });
    if (SUPPORTS_MATERIAL) {
      try { trayPanel.setBackgroundMaterial('acrylic'); } catch (_) {} // không có kính mờ thì trang tự dùng nền đặc
    }
    trayPanel.on('blur', () => { trayPanelHiddenAt = Date.now(); trayPanel?.hide(); });
    trayPanel.on('closed', () => { trayPanel = null; });
    const devUrl = process.env.VITE_DEV_SERVER_URL;
    if (devUrl) trayPanel.loadURL(new URL('tray.html', devUrl).href);
    else trayPanel.loadFile(path.join(__dirname, '..', 'dist', 'tray.html'));
    trayPanel.webContents.once('did-finish-load', openTrayPanel);
    return;
  }
  openTrayPanel();
}

function openTrayPanel() {
  if (!trayPanel || !tray) return;
  const icon = tray.getBounds();
  const { workArea } = screen.getDisplayNearestPoint({ x: icon.x, y: icon.y });
  const { width, height } = TRAY_PANEL;
  const at = (v, lo, size, box) => Math.round(Math.max(lo + 8, Math.min(lo + size - box - 8, v)));
  trayPanel.setBounds({
    x: at(icon.x + icon.width / 2 - width / 2, workArea.x, workArea.width, width),
    y: at(icon.y > workArea.y + workArea.height / 2 ? icon.y - height - 8 : icon.y + icon.height + 8, workArea.y, workArea.height, height),
    width, height,
  });
  trayPanel.webContents.send('tray-state', trayPanelState());
  trayPanel.show();
  trayPanel.focus();
}

const TRAY_ACTIONS = {
  open: () => { trayPanel?.hide(); showMainWindow(); },
  hide: () => { trayPanel?.hide(); mainWindow?.hide(); },
  pause: () => postBackend('/api/agent/pause'),
  resume: () => postBackend('/api/agent/resume'),
  stop: triggerBackendKillSwitch,
  quit: () => app.quit(),
};

// ---------- Cửa sổ chào của Lumi ----------
const splashFile = () => path.join(app.getPath('userData'), 'splash.json');

function openSplash() {
  let saved = {};
  try { saved = JSON.parse(fs.readFileSync(splashFile(), 'utf-8')); } catch (_) {} // lần đầu mở app thì chưa có tệp
  splashWindow = new BrowserWindow({
    width: 360, height: 264, frame: false, transparent: true, resizable: false, skipTaskbar: true, show: false,
    icon: path.join(__dirname, 'icon.ico'),
    webPreferences: { contextIsolation: true, nodeIntegration: false },
  });
  const query = { look: String(saved.look || 'light'), name: String(saved.name || '') };
  const devUrl = process.env.VITE_DEV_SERVER_URL;
  if (devUrl) splashWindow.loadURL(`${new URL('splash.html', devUrl)}?${new URLSearchParams(query)}`);
  else splashWindow.loadFile(path.join(__dirname, '..', 'dist', 'splash.html'), { query });
  splashWindow.once('ready-to-show', () => {
    splashShownAt = Date.now();
    splashWindow?.show();
  });
  splashWindow.on('closed', () => { splashWindow = null; });
}

/** Mở cửa sổ chính, chờ màn chào chạy đủ 4 nhịp (600 ms) nếu nó vừa hiện. */
function revealMainWindow() {
  const wait = splashWindow && splashShownAt ? Math.max(0, 900 - (Date.now() - splashShownAt)) : 0;
  setTimeout(() => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.center();
      mainWindow.show();
      mainWindow.focus();
    }
    splashWindow?.destroy();
  }, wait);
}

/** Thông báo của Windows, chỉ khi người dùng không đang nhìn vào cửa sổ chính. Bấm vào thì mở app. */
function notifyUser(note) {
  if (!mainWindow || mainWindow.isDestroyed() || !Notification.isSupported()) return;
  if (mainWindow.isVisible() && !mainWindow.isMinimized() && mainWindow.isFocused() && !isPillMode) return;
  const toast = new Notification({ title: String(note?.title || 'GlassAgent').slice(0, 80), body: String(note?.body || '').slice(0, 220), icon: path.join(__dirname, 'icon.png'), silent: true });
  toast.on('click', () => {
    showMainWindow();
    if (note?.sessionId) mainWindow.webContents.send('open-session', String(note.sessionId));
  });
  toast.show();
}

function createWindow() {
  const iconPng = path.join(__dirname, 'icon.png');
  const iconIco = path.join(__dirname, 'icon.ico');
  const windowIcon = fs.existsSync(iconIco) ? iconIco : (fs.existsSync(iconPng) ? iconPng : undefined);

  const winOptions = {
    width: 1260,
    height: 820,
    minWidth: 220,
    minHeight: 84,
    frame: false,
    transparent: true,
    backgroundColor: '#00000000',
    hasShadow: true,
    resizable: true,
    show: !splashWindow, // có màn chào thì đợi giao diện vẽ xong mới hiện
    icon: windowIcon,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  };

  mainWindow = new BrowserWindow(winOptions);
  if (SUPPORTS_MATERIAL) {
    try { mainWindow.setBackgroundMaterial('none'); } catch (_) {} // Lumi tự vẽ nền, không cần kính mờ của Windows
  }

  const devUrl = process.env.VITE_DEV_SERVER_URL;
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url && (url.startsWith('http://') || url.startsWith('https://') || url === 'ms-settings:network-status')) {
      shell.openExternal(url);
    }
    return { action: 'deny' };
  });
  mainWindow.webContents.on('will-navigate', (evt, url) => {
    if (url && (url.startsWith('http://') || url.startsWith('https://'))) {
      const isDevSelf = devUrl && url.startsWith(devUrl);
      if (!isDevSelf) {
        evt.preventDefault();
        shell.openExternal(url);
      }
    }
  });

  mainWindow.once('ready-to-show', () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    try { mainWindow.setOpacity(1); } catch (_) {}
    revealMainWindow();
  });

  mainWindow.webContents.on('did-fail-load', (_evt, code, desc) => {
    console.error('[GlassAgent] did-fail-load:', code, desc);
    if (splashWindow) revealMainWindow();
  });

  if (devUrl) {
    mainWindow.loadURL(devUrl);
  } else {
    mainWindow.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  }

  // Kéo Mini-Bar xong thì hút vào mép màn hình. 'moved' chỉ có trên Windows và macOS.
  mainWindow.on('moved', () => {
    if (!isPillMode) return;
    const b = mainWindow.getBounds();
    const to = pill.snap(b, screen.getDisplayMatching(b).workArea);
    if (to.x !== b.x || to.y !== b.y) mainWindow.setBounds(to, true);
  });
  mainWindow.on('closed', () => {
    mainWindow = null;
    trayPanel?.destroy(); // bảng ở khay còn mở ngầm thì app không tự thoát
  });
}

// ---------- Phím gọi Lumi từ bất kỳ cửa sổ nào ----------
const hotkeyFile = () => path.join(app.getPath('userData'), 'hotkey.json');
let wantedHotkey = hotkey.DEFAULT_HOTKEY;
let activeHotkey = '';
let backTo = null; // cửa sổ đang ẩn hay thu nhỏ trước khi gọi Lumi, để lần bấm sau trả về như cũ

const hotkeyState = () => ({ wanted: wantedHotkey, active: activeHotkey });

function holdHotkey() {
  hotkey.release(globalShortcut, activeHotkey);
  activeHotkey = hotkey.hold(globalShortcut, wantedHotkey, summonLumi);
}

function summonLumi() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  const shown = mainWindow.isVisible() && !mainWindow.isMinimized();
  if (isPillMode && shown && mainWindow.isFocused()) {
    mainWindow.webContents.send('summon-lumi', { open: false });
    return;
  }
  if (!isPillMode) backTo = shown ? null : mainWindow.isVisible() ? 'minimized' : 'hidden';
  if (mainWindow.isMinimized()) mainWindow.restore();
  // Agent đang gõ vào app khác thì chỉ hiện lên, không giành bàn phím.
  if (trayState.running) mainWindow.showInactive();
  else { mainWindow.show(); mainWindow.focus(); }
  mainWindow.webContents.send('summon-lumi', { open: true });
}

function setPillMode(enabled, expandedHeight = 494) {
  if (!mainWindow) return;
  const display = screen.getPrimaryDisplay();
  const workArea = display.workArea;

  if (enabled) {
    if (mainWindow.isMaximized()) {
      mainWindow.unmaximize();
    }
    if (!isPillMode) {
      const b = mainWindow.getBounds();
      if (b.width >= 600 && b.height >= 400) {
        savedFullBounds = b;
      }
    }
    isPillMode = true;
    const pillW = 376;
    const pillH = Math.max(200, Math.min(640, Number(expandedHeight) || 494));
    mainWindow.setAlwaysOnTop(true, 'screen-saver');
    if (!mainWindow.isVisible()) mainWindow.showInactive(); // đang ẩn ở khay mà có việc chạy thì phải thấy Mini-Bar
    mainWindow.setResizable(false);
    mainWindow.setMinimumSize(100, 84); // ORB của Lumi nhỏ hơn cửa sổ thường
    mainWindow.setBounds(
      {
        x: Math.max(workArea.x + 16, workArea.x + workArea.width - pillW - 20),
        y: workArea.y + 18,
        width: pillW,
        height: pillH,
      },
      false
    );
  } else {
    // a run that ends before the shrink animation finished never entered pill mode:
    // do not snap the window back to old bounds
    if (!isPillMode) return;
    isPillMode = false;
    try { mainWindow.setAlwaysOnTop(userAlwaysOnTop, userAlwaysOnTop ? 'floating' : 'normal'); } catch (_) {}
    mainWindow.setResizable(true);
    mainWindow.setMinimumSize(220, 84);
    const w = savedFullBounds.width || 1260;
    const h = savedFullBounds.height || 820;
    const x =
      savedFullBounds.x !== undefined
        ? savedFullBounds.x
        : Math.round(workArea.x + (workArea.width - w) / 2);
    const y =
      savedFullBounds.y !== undefined
        ? savedFullBounds.y
        : Math.round(workArea.y + (workArea.height - h) / 2);
    mainWindow.setBounds({ x, y, width: w, height: h }, true);
    const was = backTo;
    backTo = null;
    if (was === 'hidden') mainWindow.hide();
    else if (was === 'minimized') mainWindow.minimize();
    else mainWindow.focus();
  }
}

if (process.platform === 'win32') {
  app.setAppUserModelId('com.glassagent.windows');
}

// ---------- Tự cập nhật từ GitHub (tab Cài đặt > Cập nhật) ----------
let updater = null;
let justUpdated = null;

function setupUpdater() {
  updater = new Updater({
    packaged: app.isPackaged,
    root: path.resolve(__dirname, '..', '..'),
    stateDir: app.getPath('userData'),
    tempDir: app.getPath('temp'),
    buildInfoFile: path.join(__dirname, 'build-info.json'),
  });
  try {
    justUpdated = updater.consumeJustUpdated();
  } catch (_) {
    justUpdated = null;
  }
  updater.onStatus((st) => {
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send('update-status', st);
  });

  ipcMain.handle('update-info', () => ({
    current: updater.current(),
    status: updater.status,
    pending: updater.pendingInstaller(),
    justUpdated,
    lastCheck: updater.lastCheck || null,
  }));
  ipcMain.handle('update-check', async () => {
    try {
      return { ok: true, ...(await updater.check()) };
    } catch (e) {
      return { ok: false, error: e.message || String(e) };
    }
  });
  ipcMain.handle('update-run', async () => {
    try {
      return { ok: true, status: await updater.update() };
    } catch (e) {
      return { ok: false, error: e.message || String(e) };
    }
  });
  ipcMain.handle('update-restart', async () => {
    // Bản .exe: chạy bộ cài trước, bị Windows chặn thì không tắt app (trang Cập nhật hiện cách xử lý).
    if (app.isPackaged && updater.pendingInstaller() && !updater.launchPendingInstaller()) return false;
    quitting = true;
    if (!app.isPackaged) {
      // Chạy từ mã nguồn: backend có thể do start-dev.bat bật riêng -> tắt luôn để lần mở sau chạy code mới.
      if (process.platform === 'win32') {
        try {
          await new Promise((resolve) => {
            const t = setTimeout(resolve, 6000);
            const k = spawn('powershell', ['-NoProfile', '-Command',
            "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*uvicorn*8765*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
              { windowsHide: true, stdio: 'ignore' });
            k.on('exit', () => { clearTimeout(t); resolve(); });
            k.on('error', () => { clearTimeout(t); resolve(); });
          });
        } catch (_) {}
      }
      app.relaunch();
    }
    // Bản .exe: bộ cài đang chờ app tắt, cài xong tự mở lại app.
    setTimeout(() => app.quit(), 400);
    return true;
  });

  if (justUpdated && Notification.isSupported()) {
    try {
      new Notification({
        title: 'GlassAgent đã cập nhật xong',
        body: `Đang chạy bản mới nhất${justUpdated.run ? ` #${justUpdated.run}` : ''}${justUpdated.sha ? ` (${String(justUpdated.sha).slice(0, 7)})` : ''}.`,
      }).show();
    } catch (_) {}
  }
}

app.whenReady().then(async () => {
  // The UI is designed for light text on dark glass: make Mica/Acrylic and native menus use their
  // dark variant even when Windows itself is in light mode (otherwise white text sits on white glass).
  try { nativeTheme.themeSource = 'dark'; } catch (_) {}
  setupUpdater();

  ipcMain.on('get-auth-token', (evt) => {
    evt.returnValue = backendAuthToken || '';
  });

  ipcMain.on('remember-splash', (_evt, info) => {
    try { fs.writeFileSync(splashFile(), JSON.stringify(info)); } catch (_) {}
  });

  openSplash();
  const backendOk = await ensureBackendRunning();
  createWindow();
  createTray();
  ipcMain.on('tray-state', (_evt, state) => {
    trayState = { ...trayState, ...state, text: String(state?.text || trayState.text).slice(0, 60) };
    refreshTray();
    if (trayPanel?.isVisible()) trayPanel.webContents.send('tray-state', trayPanelState());
  });
  ipcMain.on('tray-action', (_evt, name) => TRAY_ACTIONS[name]?.());
  ipcMain.on('notify', (_evt, note) => notifyUser(note));
  if (!backendOk) {
    dialog.showMessageBox(mainWindow, {
      type: 'warning',
      title: 'Không khởi động được Backend Python',
      message: 'GlassAgent chưa kết nối được với máy chủ Python cục bộ (cổng 8765).',
      detail: 'Hãy kiểm tra xem máy đã cài Python 3.10+ (và đã chạy setup-windows.bat để cài thư viện trong .venv) chưa, sau đó mở lại ứng dụng.',
      buttons: ['Đã hiểu'],
    }).catch(() => {});
  }

  globalShortcut.register('CommandOrControl+Alt+K', () => {
    triggerBackendKillSwitch();
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('global-kill-switch');
    }
  });

  globalShortcut.register('CommandOrControl+Shift+G', () => {
    if (mainWindow && !mainWindow.isDestroyed()) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
      mainWindow.webContents.send('open-glass-lens');
    }
  });

  try { wantedHotkey = hotkey.clean(JSON.parse(fs.readFileSync(hotkeyFile(), 'utf-8')).hotkey) || wantedHotkey; } catch (_) {} // chưa đổi phím lần nào
  holdHotkey();
  ipcMain.handle('hotkey-get', hotkeyState);
  ipcMain.on('hotkey-listen', (_evt, on) => { // đang chờ người dùng bấm phím mới thì nhả phím cũ ra để bấm lại được chính nó
    if (on) { hotkey.release(globalShortcut, activeHotkey); activeHotkey = ''; } else if (!activeHotkey) holdHotkey();
  });
  ipcMain.handle('hotkey-set', (_evt, combo) => {
    const picked = hotkey.clean(combo);
    if (picked) {
      wantedHotkey = picked;
      try { fs.writeFileSync(hotkeyFile(), JSON.stringify({ hotkey: picked })); } catch (_) {}
    }
    holdHotkey();
    return { ...hotkeyState(), ok: Boolean(picked) };
  });
  ipcMain.on('keep-window', () => { backTo = null; });

  ipcMain.on('window-minimize', () => mainWindow && mainWindow.minimize());
  ipcMain.on('window-maximize', () => {
    if (!mainWindow || isPillMode) return;
    if (mainWindow.isMaximized()) mainWindow.unmaximize();
    else mainWindow.maximize();
  });
  ipcMain.on('window-close', () => mainWindow && mainWindow.close());

  ipcMain.on('set-pill-mode', (_evt, payload) => {
    const enabled = Boolean(payload?.enabled);
    const height = Number(payload?.height) || 494;
    setPillMode(enabled, height);
  });

  ipcMain.on('resize-pill', (_evt, height, width) => {
    if (!mainWindow || !isPillMode) return;
    const b = mainWindow.getBounds();
    if (width) {
      // Mini-Bar của Lumi báo cả bề ngang: giữ yên mép đang tựa khi co lại.
      const w = Math.max(100, Math.min(420, Number(width) || b.width));
      const h = Math.max(100, Math.min(640, Number(height) || b.height));
      mainWindow.setBounds(pill.resize(b, w, h, screen.getDisplayMatching(b).workArea), false);
      return;
    }
    const safeH = Math.max(200, Math.min(640, Number(height) || 494));
    mainWindow.setBounds({ x: b.x, y: b.y, width: b.width, height: safeH }, true);
  });

  ipcMain.on('trigger-kill-switch', () => {
    triggerBackendKillSwitch();
  });

  ipcMain.handle('pick-folder', async () => {
    if (!mainWindow) return null;
    const res = await dialog.showOpenDialog(mainWindow, {
      title: 'Chọn thư mục tài liệu cho GlassAgent',
      properties: ['openDirectory'],
    });
    if (res.canceled || !res.filePaths || !res.filePaths.length) return null;
    return res.filePaths[0];
  });

  ipcMain.handle('open-path', async (_evt, targetPath) => {
    if (!targetPath) return false;
    await shell.openPath(String(targetPath));
    return true;
  });

  ipcMain.on('set-window-opacity', (_evt, val) => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const safeOp = Math.max(0.35, Math.min(1.0, Number(val) || 1.0));
    try { mainWindow.setOpacity(safeOp); } catch (_) {}
  });

  ipcMain.on('set-always-on-top', (_evt, enabled) => {
    userAlwaysOnTop = Boolean(enabled);
    if (!mainWindow || mainWindow.isDestroyed() || isPillMode) return;
    try { mainWindow.setAlwaysOnTop(Boolean(enabled), enabled ? 'floating' : 'normal'); } catch (_) {}
  });

  ipcMain.handle('hide-for-capture', async (_evt, hidden, restoreOpacity = 1.0) => {
    if (!mainWindow || mainWindow.isDestroyed()) return false;
    try {
      if (hidden) {
        mainWindow.setOpacity(0);
        await new Promise((r) => setTimeout(r, 150));
      } else {
        mainWindow.setOpacity(Math.max(0.35, Math.min(1.0, Number(restoreOpacity) || 1.0)));
        mainWindow.focus();
      }
      return true;
    } catch (_) {
      return false;
    }
  });
});

app.on('before-quit', () => { quitting = true; });

app.on('will-quit', () => {
  quitting = true;
  globalShortcut.unregisterAll();
  stopSpawnedBackend();
  if (updater && app.isPackaged) updater.launchPendingInstaller();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
