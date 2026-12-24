const { contextBridge, ipcRenderer, webUtils } = require('electron');

contextBridge.exposeInMainWorld('glassElectron', {
  minimize: () => ipcRenderer.send('window-minimize'),
  maximize: () => ipcRenderer.send('window-maximize'),
  close: () => ipcRenderer.send('window-close'),
  setPillMode: (enabled, height = 112) =>
    ipcRenderer.send('set-pill-mode', { enabled, height }),
  resizePill: (height, width) => ipcRenderer.send('resize-pill', height, width),
  setTrayState: (state) => ipcRenderer.send('tray-state', state),
  onTrayState: (callback) => ipcRenderer.on('tray-state', (_evt, state) => callback(state)),
  trayAction: (name) => ipcRenderer.send('tray-action', name),
  notify: (note) => ipcRenderer.send('notify', note),
  onOpenSession: (callback) => {
    const handler = (_evt, id) => callback(id);
    ipcRenderer.on('open-session', handler);
    return () => ipcRenderer.removeListener('open-session', handler);
  },
  onSummon: (callback) => {
    const handler = (_evt, info) => callback(info);
    ipcRenderer.on('summon-lumi', handler);
    return () => ipcRenderer.removeListener('summon-lumi', handler);
  },
  keepWindow: () => ipcRenderer.send('keep-window'),
  hotkeyGet: () => ipcRenderer.invoke('hotkey-get'),
  hotkeySet: (combo) => ipcRenderer.invoke('hotkey-set', combo),
  hotkeyListen: (on) => ipcRenderer.send('hotkey-listen', on),
  rememberSplash: (info) => ipcRenderer.send('remember-splash', info),
  triggerKillSwitch: () => ipcRenderer.send('trigger-kill-switch'),
  pickFolder: () => ipcRenderer.invoke('pick-folder'),
  openPath: (targetPath) => ipcRenderer.invoke('open-path', targetPath),
  getAuthToken: () => {
    try {
      return ipcRenderer.sendSync('get-auth-token') || '';
    } catch (_) {
      return '';
    }
  },
  getPathForFile: (file) => {
    try {
      if (webUtils && typeof webUtils.getPathForFile === 'function') {
        return webUtils.getPathForFile(file) || '';
      }
    } catch (_) {}
    return (file && file.path) || '';
  },
  setWindowOpacity: (val) => ipcRenderer.send('set-window-opacity', val),
  setAlwaysOnTop: (enabled) => ipcRenderer.send('set-always-on-top', enabled),
  hideForCapture: (hidden, restoreOpacity = 1.0) =>
    ipcRenderer.invoke('hide-for-capture', hidden, restoreOpacity),
  updateInfo: () => ipcRenderer.invoke('update-info'),
  updateCheck: () => ipcRenderer.invoke('update-check'),
  updateRun: () => ipcRenderer.invoke('update-run'),
  updateRestart: () => ipcRenderer.invoke('update-restart'),
  onUpdateStatus: (callback) => {
    const handler = (_evt, st) => callback(st);
    ipcRenderer.on('update-status', handler);
    return () => ipcRenderer.removeListener('update-status', handler);
  },
  onGlobalKillSwitch: (callback) => {
    const handler = () => callback();
    ipcRenderer.on('global-kill-switch', handler);
    return () => ipcRenderer.removeListener('global-kill-switch', handler);
  },
  onOpenGlassLens: (callback) => {
    const handler = () => callback();
    ipcRenderer.on('open-glass-lens', handler);
    return () => ipcRenderer.removeListener('open-glass-lens', handler);
  },
});
