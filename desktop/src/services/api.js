const API_BASE = 'http://127.0.0.1:8765';
const WS_URL = 'ws://127.0.0.1:8765/ws/agent';

function getAuthToken() {
  try {
    return window.glassElectron?.getAuthToken?.() || '';
  } catch (_) {
    return '';
  }
}

export function buildMediaUrl(path) {
  if (!path) return '';
  if (/^https?:\/\//i.test(path) || path.startsWith('data:')) return path;
  const token = getAuthToken();
  const sep = path.includes('?') ? '&' : '?';
  return token
    ? `${API_BASE}${path}${sep}token=${encodeURIComponent(token)}`
    : `${API_BASE}${path}`;
}

async function request(path, options = {}) {
  const token = getAuthToken();
  const authHeader = token ? { 'X-Glass-Token': token } : {};
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...authHeader, ...(options.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const raw = data?.detail ?? data?.error;
    let msg = `HTTP ${res.status}`;
    if (typeof raw === 'string' && raw.trim()) {
      msg = raw;
    } else if (Array.isArray(raw)) {
      msg = raw
        .map((item) => {
          if (typeof item === 'string') return item;
          if (item && typeof item === 'object') {
            const loc = Array.isArray(item.loc) ? item.loc.join('.') : '';
            return loc ? `${loc}: ${item.msg || JSON.stringify(item)}` : (item.msg || JSON.stringify(item));
          }
          return String(item);
        })
        .join(' | ');
    } else if (raw && typeof raw === 'object') {
      msg = raw.message || raw.msg || JSON.stringify(raw);
    }
    throw new Error(msg);
  }
  return data;
}

const forSession = (sid) => (sid ? `?session_id=${encodeURIComponent(sid)}` : '');

export const api = {
  getRunLog: (sid) => request(`/api/sessions/${encodeURIComponent(sid)}/log`),
  transcribe: (wav) => request('/api/voice/transcribe', { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: wav }),
  health: () => request('/api/health'),
  localActions: () => request('/api/local-actions'),
  listHabits: () => request('/api/habits'),
  forgetHabit: (said) => request('/api/habits/forget', { method: 'POST', body: JSON.stringify({ said }) }),
  restoreHabit: (row) => request('/api/habits/restore', { method: 'POST', body: JSON.stringify(row) }),
  clearHabits: () => request('/api/habits', { method: 'DELETE' }),
  bugReport: () => request('/api/bug-report'),
  sendBugReport: (body) => request('/api/bug-report', { method: 'POST', body: JSON.stringify(body) }),
  connectBugReport: (token, repo) => request('/api/bug-report/account', { method: 'POST', body: JSON.stringify({ token, repo }) }),
  disconnectBugReport: () => request('/api/bug-report/account', { method: 'DELETE' }),
  retryBugReports: () => request('/api/bug-report/retry', { method: 'POST' }),
  discardBugReport: (id) => request(`/api/bug-report/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  unlockApp: () => request('/api/unlock', { method: 'POST' }),
  saveLumiPicture: (png) => request('/api/lumi-picture', { method: 'POST', headers: { 'Content-Type': 'image/png' }, body: png }),
  cancelTimer: (id) => request(`/api/timers/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  getThemeMedia: () => request('/api/media/themes'),
  listGalleryImages: () => request('/api/gallery/images'),
  deleteGalleryImage: (filename) =>
    request(`/api/gallery/file/${encodeURIComponent(filename)}`, { method: 'DELETE' }),
  captureScreen: () => request('/api/screen/capture', { method: 'POST' }),
  getConfig: () => request('/api/config'),
  getUsage: () => request('/api/usage'),
  resetUsage: () => request('/api/usage/reset', { method: 'POST' }),
  addKey: (provider, label, api_key) =>
    request('/api/keys', {
      method: 'POST',
      body: JSON.stringify({ provider, label, api_key }),
    }),
  patchKey: (provider, keyId, body) =>
    request(`/api/keys/${provider}/${keyId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  deleteKey: (provider, keyId) =>
    request(`/api/keys/${provider}/${keyId}`, { method: 'DELETE' }),
  fetchModels: (provider, key_id = null, api_key = null) =>
    request('/api/models/fetch', {
      method: 'POST',
      body: JSON.stringify({ provider, key_id, api_key }),
    }),
  testConnection: (provider, key_id = null, api_key = null, model = null) =>
    request('/api/test-connection', {
      method: 'POST',
      body: JSON.stringify({ provider, key_id, api_key, model }),
    }),
  updateRoles: (roles) =>
    request('/api/roles', {
      method: 'PUT',
      body: JSON.stringify(roles),
    }),
  updateSettings: (settings) =>
    request('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(settings),
    }),
  revokeAlwaysAllowed: (actionType) =>
    request(`/api/always-allowed/${encodeURIComponent(actionType)}`, {
      method: 'DELETE',
    }),
  listSkills: () => request('/api/skills'),
  getSkill: (id) => request(`/api/skills/${id}`),
  updateSkill: (id, change) => request(`/api/skills/${id}`, { method: 'PATCH', body: JSON.stringify(change) }),
  deleteSkill: (id) => request(`/api/skills/${id}`, { method: 'DELETE' }),
  restoreSkill: (id) => request(`/api/skills/${id}/restore`, { method: 'POST' }),
  listMcp: () => request('/api/mcp'),
  addMcp: (config) => request('/api/mcp', { method: 'POST', body: JSON.stringify({ config }) }),
  updateMcp: (name, change) => request(`/api/mcp/${encodeURIComponent(name)}`, { method: 'PATCH', body: JSON.stringify(change) }),
  removeMcp: (name) => request(`/api/mcp/${encodeURIComponent(name)}`, { method: 'DELETE' }),
  testMcp: (name) => request(`/api/mcp/${encodeURIComponent(name)}/test`, { method: 'POST' }),
  listDailyPlaybooks: () => request('/api/daily-playbooks'),
  listPlaybooks: () => request('/api/playbooks'),
  savePlaybook: (payload) =>
    request('/api/playbooks', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deletePlaybook: (playbookId) =>
    request(`/api/playbooks/${playbookId}`, { method: 'DELETE' }),
  listMemories: () => request('/api/memories'),
  addMemory: (category, content) =>
    request('/api/memories', {
      method: 'POST',
      body: JSON.stringify({ category, content }),
    }),
  deleteMemory: (memoryId) =>
    request(`/api/memories/${memoryId}`, { method: 'DELETE' }),
  listSchedules: () => request('/api/schedules'),
  createSchedule: (payload) =>
    request('/api/schedules', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateSchedule: (scheduleId, patch) =>
    request(`/api/schedules/${scheduleId}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  deleteSchedule: (scheduleId) =>
    request(`/api/schedules/${scheduleId}`, { method: 'DELETE' }),
  runScheduleNow: (scheduleId) =>
    request(`/api/schedules/${scheduleId}/run`, { method: 'POST' }),
  runCode: (language, code, stdin = '') =>
    request('/api/code/run', {
      method: 'POST',
      body: JSON.stringify({ language, code, stdin }),
    }),
  scanFolder: (folder_path) =>
    request('/api/folder/scan', {
      method: 'POST',
      body: JSON.stringify({ folder_path }),
    }),
  exportFolderResult: (payload) =>
    request('/api/folder/export', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  listSessions: () => request('/api/sessions'),
  createSession: (title = 'Phiên làm việc mới', temp = false) =>
    request('/api/sessions', {
      method: 'POST',
      body: JSON.stringify({ title, temp }),
    }),
  updateSession: (sessionId, patch) =>
    request(`/api/sessions/${sessionId}`, {
      method: 'PATCH',
      body: JSON.stringify(patch),
    }),
  compactSession: (sessionId) =>
    request(`/api/sessions/${sessionId}/compact`, { method: 'POST' }),
  deleteSession: (sessionId) =>
    request(`/api/sessions/${sessionId}`, { method: 'DELETE' }),
  quickPickFiles: (q = '', baseDir = '') => {
    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (baseDir) params.set('base_dir', baseDir);
    return request(`/api/fs/quick-pick?${params.toString()}`);
  },
  exportBackup: (includeKeys = false, includeSessions = true) =>
    request(`/api/backup/export?include_keys=${includeKeys ? 'true' : 'false'}&include_sessions=${includeSessions ? 'true' : 'false'}`),
  importBackup: (data, merge = true, includeDangerous = false) =>
    request('/api/backup/import', {
      method: 'POST',
      body: JSON.stringify({ data, merge, include_dangerous: includeDangerous }),
    }),
  // Không chỉ định phiên thì dừng tất cả, và tạm dừng, tiếp tục phiên đang cần.
  pauseAgent: (sid) => request(`/api/agent/pause${forSession(sid)}`, { method: 'POST' }),
  stopAgent: (sid) => request(`/api/agent/stop${forSession(sid)}`, { method: 'POST' }),
  sendApproval: (decision, session_id = null) =>
    request('/api/agent/approval', {
      method: 'POST',
      body: JSON.stringify({ decision, session_id }),
    }),
  resumeRun: (sid) => request(`/api/agent/resume${forSession(sid)}`, { method: 'POST' }),
  mobileStatus: () => request('/api/mobile/status'),
  updateMobileSettings: (patch) =>
    request('/api/mobile/settings', {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),
  mobileDoctor: () => request('/api/mobile/doctor'),
  mobileOpenPort: () => request('/api/mobile/doctor/open-port', { method: 'POST' }),
  mobileNewPin: () => request('/api/mobile/pin', { method: 'POST' }),
  regenerateMobileToken: () => request('/api/mobile/token/regenerate', { method: 'POST' }),
  mobileSend: (type, payload = {}, deviceId = null) =>
    request('/api/mobile/send', {
      method: 'POST',
      body: JSON.stringify({ type, payload, device_id: deviceId }),
    }),
  mobilePushPlaybooks: () => request('/api/mobile/push-playbooks', { method: 'POST' }),
  mobileRunOnPhone: (playbookId) =>
    request(`/api/mobile/run-on-phone/${encodeURIComponent(playbookId)}`, { method: 'POST' }),
  mobileCameraLatest: () => request('/api/mobile/camera/latest'),
  mobileFiles: () => request('/api/mobile/files'),
  mobileSendFiles: (paths, deviceId = null) =>
    request('/api/mobile/files/send', { method: 'POST', body: JSON.stringify({ paths, device_id: deviceId }) }),
  mobileCancelFile: (id) => request(`/api/mobile/files/${encodeURIComponent(id)}/cancel`, { method: 'POST' }),
  mobileCancelAllFiles: () => request('/api/mobile/files/cancel-all', { method: 'POST' }),
  mobileClearFiles: () => request('/api/mobile/files/clear', { method: 'POST' }),
  mobileOpenReceiveDir: () => request('/api/mobile/files/open-dir', { method: 'POST' }),
  mobileSyncKeys: (deviceId = null) =>
    request('/api/mobile/sync-keys', { method: 'POST', body: JSON.stringify({ device_id: deviceId }) }),
};

export function createAgentSocket(onMessage, onStatusChange) {
  let ws = null;
  let closedByUser = false;
  let reconnectTimer = null;

  function connect() {
    const token = getAuthToken();
    const url = token ? `${WS_URL}?token=${encodeURIComponent(token)}` : WS_URL;
    ws = new WebSocket(url);
    ws.onopen = () => onStatusChange?.(true);
    ws.onmessage = (evt) => {
      try {
        const data = JSON.parse(evt.data);
        onMessage?.(data);
      } catch (_) {}
    };
    ws.onclose = () => {
      onStatusChange?.(false);
      if (!closedByUser) {
        reconnectTimer = setTimeout(connect, 2000);
      }
    };
    ws.onerror = () => {
      try {
        ws.close();
      } catch (_) {}
    };
  }

  connect();

  return {
    send(payload) {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify(payload));
        return true;
      }
      return false;
    },
    close() {
      closedByUser = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) ws.close();
    },
  };
}
