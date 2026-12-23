import React, { useEffect, useState } from 'react';
import {
  X,
  Plus,
  Trash2,
  RefreshCw,
  PlugZap,
  CheckCircle2,
  XCircle,
  Cpu,
  Eye,
  Shield,
  Server,
  Minimize2,
  Play,
  Copy,
  BookOpen,
  MessageSquare,
  Code2,
  Globe,
  Image as ImageIcon,
  Brain,
  BarChart3,
  ChevronRight,
  Clock,
  Sparkles,
  Smartphone,
  Users,
  Download,
  ListChecks,
} from 'lucide-react';
import { api } from '../services/api';
import BackupRestoreCard from './BackupRestoreCard';
import MobileBridgeCard from './MobileBridgeCard';
import UpdateCard from './UpdateCard';
import SafetyCard from './SafetyCard';
import KeyRolesCard from './KeyRolesCard';
import DailyPlaybooksCard from './DailyPlaybooksCard';
import { effectiveMaterial, getSystemInfo, supportsSeeThroughGlass } from '../utils/system';
import { LUMI_EYES, LUMI_LOOKS, LUMI_WALLPAPERS, WALLPAPER_AUTO, lumiSettings } from '../lumi/looks';
import { sound } from '../lumi/sound';
import SoundCard from '../lumi/SoundCard';
import { LogList, SettingsTabs } from '../lumi/settingsTabs';

const SKILL_CONVERTER_PROMPT = `Hãy đóng vai Kỹ sư chuyển đổi Skill cho GlassAgent (Windows 10/11 Desktop Agent).
Dưới đây là Skill / Quy trình thao tác có sẵn từ AI khác (Claude in Chrome, Antigravity, hoặc hướng dẫn công việc của tôi).
Hãy chuyển đổi nó thành ĐÚNG 1 khối JSON (hoặc mảng JSON nếu có nhiều skill) theo chuẩn của GlassAgent để tôi nạp trực tiếp vào app:

{
  "title": "Tên ngắn gọn của chương trình / skill",
  "keywords": ["từ khóa 1", "từ khóa 2", "từ khóa 3"],
  "preferred_mode": "browser_cdp hoặc desktop_vision (chọn browser_cdp cho mọi việc trên web/Chrome; chọn desktop_vision cho phần mềm Windows hoặc trang có CAPTCHA)",
  "prompt_template": "Câu lệnh mẫu đầy đủ bằng tiếng Việt để khi bấm Chạy là GlassAgent thực thi ngay",
  "steps": [
    "Bước 1: Mở URL hoặc ứng dụng...",
    "Bước 2: Thao tác cụ thể (đọc DOM / click / nhập liệu / chạy lệnh)...",
    "Bước 3: Kiểm tra kết quả và tổng hợp đầu ra..."
  ],
  "fallback_notes": "Hướng xử lý dự phòng nếu gặp tình huống bất ngờ (CAPTCHA, lỗi trang, đổi giao diện)"
}

CHỈ trả về khối JSON hợp lệ để tôi copy dán vào GlassAgent.

[DÁN SKILL / QUY TRÌNH CỦA AI CŨ VÀO ĐÂY]`;

const PROVIDERS = [
  { id: 'gemini', name: 'Google Gemini' },
  { id: 'groq', name: 'Groq' },
  { id: 'anthropic', name: 'Anthropic Claude' },
  { id: 'openai', name: 'OpenAI' },
  { id: 'deepseek', name: 'DeepSeek' },
  { id: 'mistral', name: 'Mistral Studio' },
  { id: 'openrouter', name: 'OpenRouter' },
  { id: 'cloudflare', name: 'Cloudflare Workers AI' },
  { id: 'pollinations', name: 'Pollinations AI', noKey: true },
  { id: 'aihorde', name: 'AI Horde', noKey: true },
];

// When the provider of a role changes, pick a model that can actually do that job
function pickDefaultModel(roleKey, models) {
  const list = Array.isArray(models) ? models : [];
  const low = (m) => String(m || '').toLowerCase();
  const isImage = (m) => /image|imagen|flux|dall-e|gpt-image|stable|sdxl|deliberate|dreamshaper|majicmix|turbo/.test(low(m));
  const isNonChat = (m) => /embed|whisper|tts|audio|guard|transcribe|realtime/.test(low(m));
  if (roleKey === 'image_gen') return list.find(isImage) || list[0] || '';
  const textModels = list.filter((m) => !isImage(m) && !isNonChat(m));
  if (roleKey === 'vision') {
    return textModels.find((m) => /flash|pro|4o|4\.1|claude|vision|scout|maverick|pixtral|gemini/.test(low(m))) || textModels[0] || list[0] || '';
  }
  if (roleKey === 'coder') {
    return textModels.find((m) => /coder|codestral|sonnet|4\.1|pro|flash|70b/.test(low(m))) || textModels[0] || list[0] || '';
  }
  return (
    textModels.find((m) => /gemini-2\.5-flash$|llama-3\.3-70b|gpt-4o-mini|claude-sonnet|mistral-small|deepseek-chat/.test(low(m))) ||
    textModels[0] ||
    list[0] ||
    ''
  );
}

/** Hàng ba lựa chọn cùng kiểu thẻ với phần Màu giao diện. */
function LookChoice({ title, items, value, onPick }) {
  return (
    <>
      <div style={{ fontWeight: 600, fontSize: 13.5, margin: '14px 0 8px' }}>{title}</div>
      <div className="mode-choice-grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
        {items.map((x) => (
          <button key={x.id} type="button" className={`mode-choice-card ${value === x.id ? 'active' : ''}`} aria-pressed={value === x.id} onClick={() => onPick(x.id)}>
            <div style={{ fontWeight: 600, fontSize: 12.5 }}>{x.name}</div>
            <div style={{ fontSize: 11, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 2 }}>{x.desc}</div>
          </button>
        ))}
      </div>
    </>
  );
}

export default function SettingsModal({
  open,
  initialTab = 'keys',
  config,
  onClose,
  onConfigChange,
  onMinimizeToPill,
  onRunPlaybook,
  onReplayTour,
  logSessions = [],
  onOpenLog,
}) {
  const [tab, setTab] = useState(initialTab);
  const [selectedProvider, setSelectedProvider] = useState('gemini');
  const [newLabel, setNewLabel] = useState('');
  const [newApiKey, setNewApiKey] = useState('');
  const [testModel, setTestModel] = useState('');
  const [onlyFreeModels, setOnlyFreeModels] = useState(false);
  const [busyMsg, setBusyMsg] = useState('');
  const [feedback, setFeedback] = useState(null);

  const [mcpName, setMcpName] = useState('');
  const [mcpCmd, setMcpCmd] = useState('npx');
  const [mcpArgs, setMcpArgs] = useState('-y @modelcontextprotocol/server-filesystem C:\\Users');
  const [playbooks, setPlaybooks] = useState([]);
  const [importJson, setImportJson] = useState('');
  const [memories, setMemories] = useState([]);
  const [memCategory, setMemCategory] = useState('preference');
  const [memContent, setMemContent] = useState('');
  const [userNameInput, setUserNameInput] = useState(config?.settings?.user_name || '');
  const [schedules, setSchedules] = useState([]);
  const [schName, setSchName] = useState('');
  const [schType, setSchType] = useState('interval');
  const [schInterval, setSchInterval] = useState(60);
  const [schDailyTime, setSchDailyTime] = useState('08:00');
  const [schWatchPath, setSchWatchPath] = useState('');
  const [schPrompt, setSchPrompt] = useState('');
  const [usageData, setUsageData] = useState(null);
  const [usageLoading, setUsageLoading] = useState(false);
  const [expandedUsageKey, setExpandedUsageKey] = useState(null);
  const [usageFilter, setUsageFilter] = useState('all');

  useEffect(() => {
    function onEsc(e) {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose?.();
      }
    }
    window.addEventListener('keydown', onEsc);
    return () => window.removeEventListener('keydown', onEsc);
  }, [onClose]);

  useEffect(() => {
    const models = config?.providers?.[selectedProvider]?.cached_models || [];
    if (models.length === 0) {
      setTestModel('');
      return;
    }
    const savedTested = config?.providers?.[selectedProvider]?.tested_model || '';
    if (!models.includes(testModel)) {
      const preferred =
        (savedTested && models.includes(savedTested) ? savedTested : '') ||
        models.find((m) => /gemini-3\.5-flash$|gemini-3\.5-flash-lite$|gemini-flash-latest$|gemini-2\.5-flash$|llama-3\.3-70b|gpt-4o-mini|claude-3-5-sonnet|claude-sonnet/i.test(m)) ||
        models[0];
      setTestModel(preferred);
    }
  }, [selectedProvider, config]);

  async function loadUsage() {
    setUsageLoading(true);
    try {
      const res = await api.getUsage();
      if (res?.ok) {
        setUsageData(res);
        setExpandedUsageKey((prev) => {
          if (prev) return prev;
          const first = res.keys?.[0];
          return first ? `${first.provider}:${first.key_id}` : null;
        });
      }
    } catch (_) {
    } finally {
      setUsageLoading(false);
    }
  }

  useEffect(() => {
    if (open) {
      setTab(initialTab || 'keys');
      setFeedback(null);
      api.listPlaybooks().then((r) => setPlaybooks(r.playbooks || [])).catch(() => {});
      api.listMemories().then((r) => setMemories(r.memories || [])).catch(() => {});
      api.listSchedules().then((r) => setSchedules(r.schedules || [])).catch(() => {});
      loadUsage();
    }
  }, [open, initialTab]);

  useEffect(() => {
    if (open && tab === 'usage') {
      loadUsage();
    }
  }, [open, tab]);

  if (!open || !config) return null;
  const lumiOn = (config.settings?.theme_pack || 'lumi') === 'lumi';
  const lumi = lumiSettings(config.settings);

  const provData = config.providers?.[selectedProvider] || { keys: [], cached_models: [], free_models: [] };
  const freeSet = new Set(provData.free_models || []);
  const isModelFree = (provId, modelId) => {
    const fl = config.providers?.[provId]?.free_models || [];
    if (fl.includes(modelId)) return true;
    const ml = String(modelId || '').toLowerCase();
    return provId === 'openrouter' && (ml.includes(':free') || ml.endsWith('/free'));
  };
  const visibleModels = onlyFreeModels
    ? provData.cached_models.filter((m) => isModelFree(selectedProvider, m))
    : provData.cached_models;
  const freeCountForProv = provData.cached_models.filter((m) => isModelFree(selectedProvider, m)).length;

  async function handleAddKey() {
    if (!newApiKey.trim()) return;
    setBusyMsg('Đang lưu API key...');
    setFeedback(null);
    try {
      const res = await api.addKey(selectedProvider, newLabel, newApiKey);
      onConfigChange(res.config);
      setNewLabel('');
      setNewApiKey('');
      setFeedback({ ok: true, text: `Đã thêm key cho ${selectedProvider.toUpperCase()}.` });
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    } finally {
      setBusyMsg('');
    }
  }

  async function handleFetchModels(keyId = null) {
    setBusyMsg(`Đang tải toàn bộ danh sách model ${selectedProvider.toUpperCase()}...`);
    setFeedback(null);
    try {
      const res = await api.fetchModels(selectedProvider, keyId);
      if (res.ok) {
        const fresh = await api.getConfig();
        onConfigChange(fresh);
        const fc = typeof res.free_count === 'number' ? res.free_count : (res.free_models?.length || 0);
        setFeedback({
          ok: true,
          text: fc > 0
            ? `Đã tải ${res.count} model từ ${selectedProvider.toUpperCase()} (gồm ${fc} model FREE).`
            : `Đã tải ${res.count} model từ ${selectedProvider.toUpperCase()} (hãng này không có model miễn phí).`,
        });
      } else {
        setFeedback({ ok: false, text: res.error || 'Không tải được danh sách model.' });
      }
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    } finally {
      setBusyMsg('');
    }
  }

  async function handleTestConnection(keyId = null) {
    setBusyMsg(`Đang kiểm tra kết nối ${selectedProvider.toUpperCase()}...`);
    setFeedback(null);
    try {
      const res = await api.testConnection(selectedProvider, keyId, null, testModel || null);
      const fresh = await api.getConfig();
      onConfigChange(fresh);
      if (res.ok) {
        setFeedback({
          ok: true,
          text: `Kết nối thành công (${res.latency_ms}ms) • ${res.models_count} model (${res.model_tested || 'OK'}).${res.warning ? ` ⚠ ${res.warning}` : ''}`,
        });
      } else {
        setFeedback({ ok: false, text: `Kết nối thất bại: ${res.error}` });
      }
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    } finally {
      setBusyMsg('');
    }
  }

  async function handleToggleKey(keyId, enabled) {
    try {
      const res = await api.patchKey(selectedProvider, keyId, { enabled });
      onConfigChange(res.config);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleDeleteKey(keyId) {
    try {
      const res = await api.deleteKey(selectedProvider, keyId);
      onConfigChange(res.config);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleRoleChange(roleKey, field, value) {
    try {
      const current = config.model_roles[roleKey] || config.model_roles.coordinator || { provider: 'groq', model: '' };
      const updated = { ...current, [field]: value };
      if (field === 'provider') {
        const models = config.providers[value]?.cached_models || [];
        updated.model = pickDefaultModel(roleKey, models);
      }
      const res = await api.updateRoles({ [roleKey]: updated });
      onConfigChange(res.config);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleSettingPatch(patch) {
    try {
      const res = await api.updateSettings(patch);
      onConfigChange(res.config);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  function pickLook(id) {
    if (id === 'dark') sound.track('night');
    sound.sfx('theme_switch');
    handleSettingPatch({ lumi_look: id });
  }

  async function handleRevokeAlways(actionType) {
    try {
      const res = await api.revokeAlwaysAllowed(actionType);
      onConfigChange(res.config);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleAddMcp() {
    if (!mcpName.trim() || !mcpCmd.trim()) return;
    try {
      const next = [
        ...(config.mcp_servers || []),
        {
          id: String(Date.now()),
          name: mcpName.trim(),
          command: mcpCmd.trim(),
          args: mcpArgs.trim(),
          enabled: true,
        },
      ];
      const res = await api.saveMcpServers(next);
      onConfigChange(res.config);
      setMcpName('');
      setFeedback({ ok: true, text: 'Đã thêm MCP server.' });
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleDeleteMcp(id) {
    try {
      const next = (config.mcp_servers || []).filter((s) => s.id !== id);
      const res = await api.saveMcpServers(next);
      onConfigChange(res.config);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleTestMcp(server) {
    setBusyMsg(`Đang kiểm tra MCP server "${server.name}"...`);
    setFeedback(null);
    try {
      const res = await api.testMcpServer(server);
      if (res.ok) {
        setFeedback({ ok: true, text: `MCP "${server.name}" sẵn sàng (${res.tools_count} tools).` });
      } else {
        setFeedback({ ok: false, text: `Lỗi MCP "${server.name}": ${res.error}` });
      }
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    } finally {
      setBusyMsg('');
    }
  }

  async function handleCopySkillPrompt() {
    try {
      await navigator.clipboard.writeText(SKILL_CONVERTER_PROMPT);
      sound.sfx('copy_clip');
      setFeedback({ ok: true, text: 'Đã copy Prompt chuyển đổi Skill! Hãy dán kèm Skill AI cũ vào Claude/Gemini rồi dán JSON kết quả xuống dưới.' });
    } catch (err) {
      setFeedback({ ok: false, text: 'Không copy được: ' + err.message });
    }
  }

  async function handleImportPlaybook() {
    const raw = importJson.trim();
    if (!raw) return;
    setBusyMsg('Đang nạp Skill vào danh sách...');
    setFeedback(null);
    try {
      const cleaned = raw.replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/i, '').trim();
      const parsed = JSON.parse(cleaned);
      const items = Array.isArray(parsed) ? parsed : [parsed];
      let latestList = playbooks;
      for (const item of items) {
        if (!item || !item.title) continue;
        const res = await api.savePlaybook({
          title: String(item.title),
          keywords: Array.isArray(item.keywords) ? item.keywords.map(String) : [],
          preferred_mode: item.preferred_mode === 'desktop_vision' ? 'desktop_vision' : 'browser_cdp',
          steps: Array.isArray(item.steps) ? item.steps.map(String) : [],
          fallback_notes: String(item.fallback_notes || ''),
          prompt_template: String(item.prompt_template || item.title),
          source: 'imported',
        });
        latestList = res.playbooks || latestList;
      }
      setPlaybooks(latestList);
      setImportJson('');
      setFeedback({ ok: true, text: `Đã nạp ${items.length} chương trình/skill vào GlassAgent!` });
    } catch (err) {
      setFeedback({ ok: false, text: 'JSON chưa hợp lệ: ' + err.message });
    } finally {
      setBusyMsg('');
    }
  }

  async function handleAddMemory() {
    if (!memContent.trim()) return;
    try {
      const res = await api.addMemory(memCategory, memContent.trim());
      setMemories(res.memories || []);
      setMemContent('');
      setFeedback({ ok: true, text: 'Đã lưu vào Bộ nhớ dài hạn!' });
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleDeleteMemory(id) {
    try {
      const res = await api.deleteMemory(id);
      setMemories(res.memories || []);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleCreateSchedule() {
    if (!schName.trim() || !schPrompt.trim()) return;
    try {
      const res = await api.createSchedule({
        name: schName.trim(),
        prompt: schPrompt.trim(),
        trigger_type: schType,
        interval_minutes: Number(schInterval) || 60,
        daily_time: schDailyTime || '08:00',
        watch_path: schWatchPath.trim(),
        enabled: true,
      });
      setSchedules(res.schedules || []);
      setSchName('');
      setSchPrompt('');
      setFeedback({ ok: true, text: 'Đã tạo lịch chạy tự động!' });
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleToggleSchedule(sch) {
    try {
      const res = await api.updateSchedule(sch.id, { enabled: !sch.enabled });
      setSchedules(res.schedules || []);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleRunScheduleNow(id) {
    try {
      await api.runScheduleNow(id);
      onClose?.();
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleDeleteSchedule(id) {
    try {
      const res = await api.deleteSchedule(id);
      setSchedules(res.schedules || []);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleRunOnPhone(pb) {
    try {
      await api.mobileRunOnPhone(pb.id); // có từ PR #5 (cầu nối)
      setFeedback({ ok: true, text: `Đã nhờ điện thoại chạy: ${pb.title}` });
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  async function handleDeletePlaybook(id) {
    try {
      const res = await api.deletePlaybook(id);
      setPlaybooks(res.playbooks || []);
    } catch (err) {
      setFeedback({ ok: false, text: err.message });
    }
  }

  return (
    <div className="modal-overlay no-drag" onClick={onClose}>
      <div className="modal modal-minimal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div style={{ fontSize: 15.5, fontWeight: 600, letterSpacing: '-0.01em' }}>Cài đặt</div>
          <button className="sb-icon-btn" onClick={onClose} aria-label="Đóng cài đặt">
            <X size={16} />
          </button>
        </div>

        <div className="settings-layout">
          {lumiOn ? <SettingsTabs tab={tab} onPick={setTab} /> : (
          <aside className="settings-nav">
            <div className="settings-nav-group">Trí tuệ nhân tạo</div>
            <button className={`settings-nav-btn ${tab === 'keys' ? 'active' : ''}`} onClick={() => setTab('keys')}>
              <span className="settings-nav-label"><PlugZap size={14} /> API Key và Model</span>
            </button>
            <button className={`settings-nav-btn ${tab === 'roles' ? 'active' : ''}`} onClick={() => setTab('roles')}>
              <span className="settings-nav-label"><Cpu size={14} /> Chia vai Model</span>
            </button>
            <button className={`settings-nav-btn ${tab === 'usage' ? 'active' : ''}`} onClick={() => setTab('usage')}>
              <span className="settings-nav-label"><BarChart3 size={14} /> Hạn mức</span>
              {usageData?.summary?.today_calls_all_keys > 0 && (
                <span className="settings-nav-badge">{usageData.summary.today_calls_all_keys}</span>
              )}
            </button>
            <button className={`settings-nav-btn ${tab === 'keyroles' ? 'active' : ''}`} onClick={() => setTab('keyroles')}>
              <span className="settings-nav-label"><Users size={14} /> Chế độ Key API</span>
            </button>

            <div className="settings-nav-group">Trải nghiệm</div>
            <button className={`settings-nav-btn ${tab === 'appearance' ? 'active' : ''}`} onClick={() => setTab('appearance')}>
              <span className="settings-nav-label"><Sparkles size={14} /> Giao diện</span>
            </button>
            <button className={`settings-nav-btn ${tab === 'safety' ? 'active' : ''}`} onClick={() => setTab('safety')}>
              <span className="settings-nav-label"><Shield size={14} /> Chế độ và An toàn</span>
            </button>
            <button className={`settings-nav-btn ${tab === 'memories' ? 'active' : ''}`} onClick={() => setTab('memories')}>
              <span className="settings-nav-label"><Brain size={14} /> Bộ nhớ</span>
              {memories.length > 0 && <span className="settings-nav-badge">{memories.length}</span>}
            </button>

            <div className="settings-nav-group">Tự động hóa</div>
            <button className={`settings-nav-btn ${tab === 'skills' ? 'active' : ''}`} onClick={() => setTab('skills')}>
              <span className="settings-nav-label"><BookOpen size={14} /> Skill / Quy trình</span>
              {playbooks.length > 0 && <span className="settings-nav-badge">{playbooks.length}</span>}
            </button>
            <button className={`settings-nav-btn ${tab === 'daily' ? 'active' : ''}`} onClick={() => setTab('daily')}>
              <span className="settings-nav-label"><ListChecks size={14} /> Quy trình có sẵn</span>
            </button>
            <button className={`settings-nav-btn ${tab === 'schedules' ? 'active' : ''}`} onClick={() => setTab('schedules')}>
              <span className="settings-nav-label"><Clock size={14} /> Lịch chạy</span>
              {schedules.length > 0 && <span className="settings-nav-badge">{schedules.length}</span>}
            </button>
            <button className={`settings-nav-btn ${tab === 'mcp' ? 'active' : ''}`} onClick={() => setTab('mcp')}>
              <span className="settings-nav-label"><Server size={14} /> MCP Servers</span>
            </button>
            <button className={`settings-nav-btn ${tab === 'mobile' ? 'active' : ''}`} onClick={() => setTab('mobile')}>
              <span className="settings-nav-label"><Smartphone size={14} /> Kết nối điện thoại</span>
            </button>
            <button className={`settings-nav-btn ${tab === 'update' ? 'active' : ''}`} onClick={() => setTab('update')}>
              <span className="settings-nav-label"><Download size={14} /> Cập nhật</span>
            </button>
          </aside>
          )}

          <div className="settings-pane">
            <div className="settings-pane-head">
              <div className="settings-pane-title">
                {tab === 'keys' && 'API Key và Model'}
                {tab === 'roles' && 'Chia vai Model'}
                {tab === 'usage' && 'Hạn mức sử dụng'}
                {tab === 'appearance' && 'Giao diện'}
                {tab === 'safety' && 'Chế độ và An toàn'}
                {tab === 'memories' && 'Bộ nhớ cá nhân'}
                {tab === 'skills' && 'Skill / Quy trình'}
                {tab === 'daily' && 'Quy trình có sẵn'}
                {tab === 'schedules' && 'Lịch chạy tự động'}
                {tab === 'mcp' && 'MCP Servers'}
                {tab === 'mobile' && 'Kết nối điện thoại'}
                {tab === 'keyroles' && 'Chế độ Key API'}
                {tab === 'update' && 'Cập nhật'}
                {tab === 'logs' && 'Việc đã chạy'}
              </div>
              <div className="settings-pane-sub">
                {tab === 'keys' && 'Kết nối nhà cung cấp AI, kiểm tra key và xem danh sách model sẵn có.'}
                {tab === 'roles' && 'Chọn model tối ưu cho từng vai trò: Trò chuyện, Tìm kiếm, Tạo ảnh, Code và Agent.'}
                {tab === 'usage' && 'Theo dõi tổng lượt gọi Free và Trả phí theo từng ngày, key và model.'}
                {tab === 'appearance' && 'Tùy chỉnh chủ đề nền, hiệu ứng kính và âm thanh phản hồi.'}
                {tab === 'safety' && 'Chọn chế độ AI, mức độ tự chủ và giới hạn an toàn khi thực thi.'}
                {tab === 'memories' && 'Lưu tên của bạn và các ghi nhớ lâu dài để AI hiểu ngữ cảnh tốt hơn.'}
                {tab === 'skills' && 'Quản lý và nạp nhanh các quy trình làm việc lặp lại.'}
                {tab === 'daily' && '100 việc hằng ngày viết sẵn từng bước. Chọn việc, thêm thông tin nếu cần rồi bấm Chạy.'}
                {tab === 'schedules' && 'Hẹn giờ tự động chạy tác vụ hoặc theo dõi thay đổi trong thư mục.'}
                {tab === 'mcp' && 'Kết nối thêm công cụ ngoài chuẩn Model Context Protocol.'}
                {tab === 'mobile' && 'Quét mã QR bằng app GlassAgent Android để đồng bộ clipboard, Kĩ Năng và lệnh Agent qua Wi-Fi.'}
                {tab === 'keyroles' && '1 key làm Điều phối cho mọi chế độ, 5 Sub-Agent chỉ được gọi khi cần. Đặt số lần gọi mỗi phút cho từng key.'}
                {tab === 'update' && 'Tải bản mới nhất từ GitHub. Cập nhật xong, tắt và mở lại app là dùng bản mới.'}
                {tab === 'logs' && 'Chọn một việc để xem lại từng bước Agent đã làm, đã hỏi và đã dừng.'}
              </div>
            </div>

          {busyMsg && <div style={{ fontSize: 12.5, color: 'var(--p-7dd3fc, #7dd3fc)' }}>{busyMsg}</div>}
          {feedback && (
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 8,
                padding: '9px 12px',
                borderRadius: 11,
                fontSize: 12.5,
                background: feedback.ok ? 'rgba(16,185,129,0.20)' : 'rgba(244,63,94,0.20)',
                border: `1px solid ${feedback.ok ? 'rgba(52,211,153,0.48)' : 'rgba(251,113,133,0.48)'}`,
              }}
            >
              {feedback.ok ? <CheckCircle2 size={15} color="#34d399" /> : <XCircle size={15} color="#fb7185" />}
              <span>{feedback.text}</span>
            </div>
          )}

          {tab === 'keys' && (
            <>
              <div className="provider-pills">
                {PROVIDERS.map((p) => {
                  const cnt = config.providers?.[p.id]?.keys?.length || 0;
                  return (
                    <button
                      key={p.id}
                      className={`provider-pill-btn ${selectedProvider === p.id ? 'active' : ''}`}
                      onClick={() => setSelectedProvider(p.id)}
                      title={p.noKey ? `${p.name} — Miễn phí, không cần API Key` : p.name}
                    >
                      <span>{p.name}</span>
                      {p.noKey ? (
                        <span className="provider-free-tag">FREE</span>
                      ) : cnt > 0 ? (
                        <span className="settings-nav-badge">{cnt}</span>
                      ) : null}
                    </button>
                  );
                })}
              </div>

              {(selectedProvider === 'pollinations' || selectedProvider === 'aihorde') && (
                <div className="s-card" style={{ background: 'rgba(16,185,129,0.12)', borderColor: 'rgba(52,211,153,0.35)' }}>
                  <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--p-6ee7b7, #6ee7b7)' }}>
                    {selectedProvider === 'pollinations' ? 'Pollinations AI' : 'AI Horde'} — Miễn phí 100%, không cần API Key
                  </div>
                  <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / 0.78)' }}>
                    Bạn chỉ cần sang tab <b>Chia vai Model</b> → mục <b>AI Tạo ảnh</b> và chọn <b>{selectedProvider === 'pollinations' ? 'Pollinations AI' : 'AI Horde'}</b> là dùng được ngay (không bắt buộc thêm key bên dưới).
                  </div>
                </div>
              )}

              <div className="s-card">
                <div style={{ fontWeight: 600, fontSize: 13 }}>
                  {(selectedProvider === 'pollinations' || selectedProvider === 'aihorde')
                    ? `Kiểm tra kết nối và API Key tùy chọn cho ${selectedProvider.toUpperCase()} (không bắt buộc)`
                    : `Thêm API Key cho ${selectedProvider.toUpperCase()}`}
                </div>
                <div className="grid-3">
                  <input
                    className="s-input"
                    placeholder="Tên gợi nhớ (vd: Key chính)"
                    value={newLabel}
                    onChange={(e) => setNewLabel(e.target.value)}
                  />
                  <input
                    className="s-input"
                    type="password"
                    placeholder={
                      selectedProvider === 'cloudflare'
                        ? 'Dán dạng ACCOUNT_ID:API_TOKEN vào đây...'
                        : 'Dán API Key vào đây...'
                    }
                    value={newApiKey}
                    onChange={(e) => setNewApiKey(e.target.value)}
                  />
                  <button className="mini-btn peach" onClick={handleAddKey}>
                    <Plus size={14} /> Thêm
                  </button>
                </div>

                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                  <button className="mini-btn" onClick={() => handleFetchModels()}>
                    <RefreshCw size={13} /> Tải lại danh sách tất cả model theo key
                  </button>
                  <select
                    className="s-select"
                    style={{ flex: 1, minWidth: 190 }}
                    value={testModel}
                    onChange={(e) => setTestModel(e.target.value)}
                    disabled={provData.cached_models.length === 0}
                    title="Chọn model dùng để kiểm tra kết nối"
                  >
                    {provData.cached_models.length === 0 ? (
                      <option value="">Bấm tải danh sách model trước...</option>
                    ) : (
                      provData.cached_models.map((m) => (
                        <option key={m} value={m}>
                          Model test: {m}{isModelFree(selectedProvider, m) ? ' [FREE]' : ''}
                        </option>
                      ))
                    )}
                  </select>
                  <button
                    className="mini-btn success"
                    onClick={() => handleTestConnection()}
                    disabled={!testModel && provData.cached_models.length > 0}
                  >
                    <PlugZap size={13} /> Kiểm tra kết nối
                  </button>
                </div>
              </div>

              {(!(selectedProvider === 'pollinations' || selectedProvider === 'aihorde') || provData.keys.length > 0) && (
              <div className="s-card">
                <div style={{ fontWeight: 600, fontSize: 13 }}>
                  Danh sách Key đã lưu ({provData.keys.length})
                </div>
                {provData.keys.length === 0 && (
                  <div style={{ fontSize: 12.5, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                    Chưa có key nào cho hãng này.
                  </div>
                )}
                {provData.keys.map((k) => (
                  <div
                    key={k.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 10,
                      padding: '8px 10px',
                      borderRadius: 10,
                      background: 'rgb(var(--ink, 255 255 255) / 0.06)',
                    }}
                  >
                    <div>
                      <div style={{ fontSize: 13, fontWeight: 600 }}>
                        {k.label}{' '}
                        <span style={{ fontWeight: 400, color: 'rgb(var(--ink, 255 255 255) / .78)', fontSize: 12 }}>
                          ({k.masked_key})
                        </span>
                      </div>
                      <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                        Trạng thái: {k.status}
                        {k.last_latency_ms ? ` • ${k.last_latency_ms}ms` : ''}
                        {k.last_error ? ` • ${k.last_error}` : ''}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 6 }}>
                      <button className="mini-btn" onClick={() => handleTestConnection(k.id)}>
                        <PlugZap size={12} /> Test
                      </button>
                      <button
                        className={`mini-btn ${k.enabled ? 'success' : ''}`}
                        onClick={() => handleToggleKey(k.id, !k.enabled)}
                      >
                        {k.enabled ? 'Đang bật' : 'Đang tắt'}
                      </button>
                      <button className="mini-btn danger" onClick={() => handleDeleteKey(k.id)} title="Xóa key">
                        <Trash2 size={13} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
              )}

              <div className="s-card">
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>
                    Model đã tải ({provData.cached_models.length})
                    {freeCountForProv > 0 && (
                      <span style={{ marginLeft: 8, fontSize: 11, fontWeight: 600, color: 'var(--p-34d399, #34d399)' }}>
                        • {freeCountForProv} FREE
                      </span>
                    )}
                  </div>
                  <div style={{ display: 'flex', gap: 6 }}>
                    <button
                      type="button"
                      className={`mini-btn ${!onlyFreeModels ? 'peach' : ''}`}
                      style={{ padding: '4px 9px', fontSize: 11.5 }}
                      onClick={() => setOnlyFreeModels(false)}
                    >
                      Tất cả ({provData.cached_models.length})
                    </button>
                    <button
                      type="button"
                      className={`mini-btn ${onlyFreeModels ? 'success' : ''}`}
                      style={{ padding: '4px 9px', fontSize: 11.5 }}
                      onClick={() => setOnlyFreeModels(true)}
                    >
                      Chỉ FREE ({freeCountForProv})
                    </button>
                  </div>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, maxHeight: 150, overflowY: 'auto' }}>
                  {visibleModels.length === 0 ? (
                    <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                      Hãng này hiện không có model miễn phí trong danh sách.
                    </div>
                  ) : (
                    visibleModels.map((m) => {
                      const free = isModelFree(selectedProvider, m);
                      return (
                        <button
                          key={m}
                          type="button"
                          className={`agent-tag ${testModel === m ? 'coord' : ''}`}
                          style={{
                            fontWeight: testModel === m ? 600 : 400,
                            cursor: 'pointer',
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 5,
                            borderColor: free ? 'rgba(52,211,153,0.45)' : undefined,
                          }}
                          onClick={() => setTestModel(m)}
                          title={free ? 'Model miễn phí (FREE) — bấm để chọn làm model test' : 'Bấm để chọn model này làm model test'}
                        >
                          <span>{m}</span>
                          {free && (
                            <span
                              style={{
                                fontSize: 9.5,
                                fontWeight: 700,
                                padding: '1px 5px',
                                borderRadius: 999,
                                background: 'rgba(16,185,129,0.25)',
                                color: 'var(--p-6ee7b7, #6ee7b7)',
                                border: '1px solid rgba(52,211,153,0.45)',
                              }}
                            >
                              FREE
                            </span>
                          )}
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            </>
          )}

          {tab === 'roles' && (() => {
            const roleDefs = [
              {
                key: 'chat',
                title: 'AI Chatbot (Trò chuyện thường)',
                hint: 'Dùng cho chế độ Trò chuyện hàng ngày khi không bật Tìm kiếm hay Suy nghĩ. Gợi ý: Groq Llama 3.3 70B, Gemini Flash hoặc OpenRouter :free.',
                icon: <MessageSquare size={15} color="#34d399" />,
                fallback: config.model_roles.coordinator,
              },
              {
                key: 'search',
                title: 'AI Tìm kiếm (Tự đổi khi bật Tìm kiếm)',
                hint: 'Tự động kích hoạt khi bạn bật nút Tìm kiếm ở thanh chat. Gợi ý: Gemini Flash (tích hợp Google Search trực tiếp) hoặc model nhanh.',
                icon: <Globe size={15} color="#38bdf8" />,
                fallback: config.model_roles.chat || config.model_roles.coordinator,
              },
              {
                key: 'thinking',
                title: 'AI Suy luận sâu (Tự đổi khi bật Suy nghĩ)',
                hint: 'Tự động kích hoạt khi bạn bật nút Suy nghĩ (Chain-of-Thought). Gợi ý: Gemini 2.5 Pro, DeepSeek Reasoner, GPT-OSS 120B (Groq) hoặc Claude Sonnet.',
                icon: <Brain size={15} color="#f472b6" />,
                fallback: config.model_roles.chat || config.model_roles.coordinator,
              },
              {
                key: 'image_gen',
                title: 'AI Tạo ảnh (Hỗ trợ ảnh tham chiếu)',
                hint: 'Dùng riêng cho chế độ Tạo ảnh. Hỗ trợ không cần API Key với Pollinations AI (flux/turbo) hoặc AI Horde, và có key với Gemini / OpenAI / OpenRouter / Cloudflare.',
                icon: <ImageIcon size={15} color="#4A78B0" />,
                fallback: config.model_roles.chat || config.model_roles.coordinator,
              },
              {
                key: 'coder',
                title: 'AI Lập trình / Code (Dựng Web · Viết Code)',
                hint: 'Dùng cho chế độ Chuyên nghiệp (Dựng Web responsive và Viết Code đa ngôn ngữ trên Canvas). Gợi ý: Gemini 2.5 Flash/Pro, Claude Sonnet, DeepSeek hoặc Codestral.',
                icon: <Code2 size={15} color="#a78bfa" />,
                fallback: config.model_roles.coordinator,
              },
              {
                key: 'coordinator',
                title: 'Agent Điều phối (Tự chủ · Lập kế hoạch · MCP)',
                hint: 'Dùng cho chế độ Agent tự động điều khiển trình duyệt và gọi công cụ MCP. Gợi ý: Groq hoặc Gemini Flash để phản hồi nhanh.',
                icon: <Cpu size={15} color="#38bdf8" />,
                fallback: { provider: 'groq', model: 'llama-3.3-70b-versatile' },
              },
              {
                key: 'vision',
                title: 'Agent Vision (Nhìn màn hình · Phân tích ảnh/video)',
                hint: 'Dùng cho Computer Use và tự động đọc ảnh/video đính kèm trong khung chat. Gợi ý: Gemini 2.5 Pro/Flash, Claude Sonnet hoặc GPT-4o.',
                icon: <Eye size={15} color="#F5C353" />,
                fallback: { provider: 'gemini', model: 'gemini-2.5-pro' },
              },
            ];
            return (
              <>
                {roleDefs.map((rd) => {
                  const roleVal = config.model_roles?.[rd.key] || rd.fallback;
                  const cachedModels = config.providers?.[roleVal.provider]?.cached_models || [];
                  // keep the model really in use visible even if it is not in the cached list
                  const provModels = roleVal.model && !cachedModels.includes(roleVal.model) ? [roleVal.model, ...cachedModels] : cachedModels;
                  return (
                    <div key={rd.key} className="s-card">
                      <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
                        {rd.icon} {rd.title}
                      </div>
                      <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                        {rd.hint}
                      </div>
                      <div className="grid-2">
                        <select
                          className="s-select"
                          value={roleVal.provider}
                          onChange={(e) => handleRoleChange(rd.key, 'provider', e.target.value)}
                        >
                          {PROVIDERS.map((p) => (
                            <option key={p.id} value={p.id}>{p.name}</option>
                          ))}
                        </select>
                        <select
                          className="s-select"
                          value={roleVal.model}
                          onChange={(e) => handleRoleChange(rd.key, 'model', e.target.value)}
                        >
                          {provModels.map((m) => (
                            <option key={m} value={m}>
                              {m}{isModelFree(roleVal.provider, m) ? ' [FREE]' : ''}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>
                  );
                })}
              </>
            );
          })()}

          {tab === 'safety' && (
            <>
              <div className="s-card">
                <div style={{ fontWeight: 600, fontSize: 13.5 }}>Chế độ ứng dụng</div>
                <div className="mode-choice-grid">
                  <button
                    type="button"
                    className={`mode-choice-card ${(config.settings.app_mode || 'basic') === 'basic' ? 'active' : ''}`}
                    onClick={() => handleSettingPatch({ app_mode: 'basic' })}
                  >
                    <div style={{ fontWeight: 600, fontSize: 13 }}>Cơ bản</div>
                    <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 3 }}>
                      Trò chuyện · Tạo ảnh · Agent{lumiOn ? ' · Code Web' : ''}
                    </div>
                  </button>
                  <button
                    type="button"
                    className={`mode-choice-card ${config.settings.app_mode === 'pro' ? 'active' : ''}`}
                    onClick={() => handleSettingPatch({ app_mode: 'pro' })}
                  >
                    <div style={{ fontWeight: 600, fontSize: 13 }}>Chuyên nghiệp</div>
                    <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 3 }}>
                      Trò chuyện · Tạo ảnh · Agent · {lumiOn ? 'Code Web' : 'Dựng Web'} · Viết Code
                    </div>
                  </button>
                </div>
              </div>
              <div className="s-card">
                <div style={{ fontWeight: 600, fontSize: 13.5 }}>Chế độ AI</div>
                <div className="mode-choice-grid cols-3">
                  {[
                    { id: 'fast', title: 'Nhanh', desc: 'Gọn nhẹ · Đi thẳng kết quả' },
                    { id: 'thorough', title: 'Xem kĩ', desc: 'Phân tích kỹ · Đầy đủ chi tiết' },
                    { id: 'careful', title: 'Cẩn trọng', desc: 'Soát lỗi chặt · Ưu tiên an toàn' },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      className={`mode-choice-card ${(config.settings.ai_profile || 'thorough') === opt.id ? 'active' : ''}`}
                      onClick={() => handleSettingPatch({ ai_profile: opt.id })}
                    >
                      <div style={{ fontWeight: 600, fontSize: 13 }}>{opt.title}</div>
                      <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 3 }}>
                        {opt.desc}
                      </div>
                    </button>
                  ))}
                </div>
                <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .7)' }}>
                  Mức suy nghĩ của AI: Nhanh = low · Xem kĩ = medium · Cẩn trọng = high. Áp dụng cho mọi chế độ (Trò chuyện, Tìm kiếm, Suy nghĩ, Code, Agent) và mọi nhà cung cấp hỗ trợ.
                </div>
              </div>
              <div className="s-card">
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 13 }}>Thu gọn thành Mini-Bar nổi</div>
                    <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                      Thu gọn thành thanh nhỏ nổi trên màn hình.
                    </div>
                  </div>
                  <button
                    className="mini-btn peach"
                    onClick={() => {
                      onClose();
                      onMinimizeToPill?.();
                    }}
                  >
                    <Minimize2 size={13} /> Thu gọn ngay
                  </button>
                </div>
              </div>

              <div className="s-card">
                <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 13, gap: 12 }}>
                  <span>
                    Tự xoay key và chuyển provider khi hết quota
                    <span style={{ display: 'block', fontSize: 11, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 2 }}>
                      Tự chuyển sang key/provider dự phòng còn hạn mức.
                    </span>
                  </span>
                  <input
                    type="checkbox"
                    checked={config.settings.auto_rotate_until_done !== false}
                    onChange={(e) => handleSettingPatch({ auto_rotate_until_done: e.target.checked })}
                  />
                </label>

                <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 13 }}>
                  <span>Tạm dừng khi hết toàn bộ hạn mức</span>
                  <input
                    type="checkbox"
                    checked={Boolean(config.settings.auto_pause_on_quota)}
                    onChange={(e) => handleSettingPatch({ auto_pause_on_quota: e.target.checked })}
                  />
                </label>

                <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 13 }}>
                  <span>Tự thu gọn Mini-Bar khi chạy Agent</span>
                  <input
                    type="checkbox"
                    checked={Boolean(config.settings.auto_minimize_to_pill)}
                    onChange={(e) => handleSettingPatch({ auto_minimize_to_pill: e.target.checked })}
                  />
                </label>

                <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 13 }}>
                  <span>Thông báo Windows khi xong việc hoặc cần bạn duyệt</span>
                  <input
                    type="checkbox"
                    checked={config.settings.notify_done !== false}
                    onChange={(e) => handleSettingPatch({ notify_done: e.target.checked })}
                  />
                </label>

                <div className="grid-2" style={{ marginTop: 4 }}>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                    <span style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>Giới hạn thời gian mặc định (giây)</span>
                    <input
                      className="s-input"
                      type="number"
                      min={30}
                      max={7200}
                      value={config.settings.default_time_limit_sec}
                      onChange={(e) =>
                        handleSettingPatch({ default_time_limit_sec: Number(e.target.value) || 300 })
                      }
                    />
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                    <span style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>Số bước tối đa mỗi phiên</span>
                    <input
                      className="s-input"
                      type="number"
                      min={5}
                      max={300}
                      value={config.settings.max_steps}
                      onChange={(e) =>
                        handleSettingPatch({ max_steps: Number(e.target.value) || 60 })
                      }
                    />
                  </div>
                </div>
              </div>

              <SafetyCard settings={config.settings} onChange={handleSettingPatch} />

              <div className="s-card">
                <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
                  <Shield size={14} color="#34d399" /> Các lệnh đã chọn "Luôn luôn cho phép"
                </div>
                {(config.always_allowed_actions || []).length === 0 ? (
                  <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                    Chưa có lệnh nào được cấp quyền tự động vĩnh viễn.
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    {config.always_allowed_actions.map((act) => (
                      <button
                        key={act}
                        className="mini-btn"
                        onClick={() => handleRevokeAlways(act)}
                        title="Bấm để thu hồi quyền này"
                      >
                        {act} <X size={12} />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}

          {tab === 'skills' && (
            <>
              <div className="s-card">
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
                    <BookOpen size={14} color="#FBBC94" /> Prompt chuyển đổi Skill AI khác (Claude / Antigravity)
                  </div>
                  <button className="mini-btn peach" onClick={handleCopySkillPrompt}>
                    <Copy size={12} /> Copy Prompt mẫu
                  </button>
                </div>
                <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                  Công thức: <b>Prompt mẫu + Skill AI cũ = JSON Skill mới</b> → dán JSON vào ô bên dưới để nạp vào app.
                </div>
                <textarea
                  className="s-input"
                  readOnly
                  rows={5}
                  value={SKILL_CONVERTER_PROMPT}
                  style={{ fontFamily: 'Consolas, monospace', fontSize: 11.5, opacity: 0.9, resize: 'vertical' }}
                />
                <textarea
                  className="s-input"
                  rows={4}
                  placeholder='Dán JSON Skill mới do Claude / Antigravity / Gemini tạo ra vào đây...'
                  value={importJson}
                  onChange={(e) => setImportJson(e.target.value)}
                  style={{ fontFamily: 'Consolas, monospace', fontSize: 11.5, resize: 'vertical' }}
                />
                <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                  <button className="mini-btn success" onClick={handleImportPlaybook}>
                    <Plus size={13} /> Nạp vào danh sách chương trình
                  </button>
                </div>
              </div>

              <div className="s-card">
                <div style={{ fontWeight: 600, fontSize: 13 }}>
                  Danh sách chương trình / Skill đã lưu ({playbooks.length})
                </div>
                {playbooks.length === 0 && (
                  <div style={{ fontSize: 12.5, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                    Chưa có chương trình nào. Bạn có thể nạp từ Prompt ở trên hoặc để AI tự học sau khi hoàn thành công việc mới.
                  </div>
                )}
                {playbooks.map((pb) => (
                  <div
                    key={pb.id}
                    style={{
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 6,
                      padding: '10px 12px',
                      borderRadius: 12,
                      background: 'rgb(var(--ink, 255 255 255) / 0.06)',
                      border: '1px solid rgb(var(--ink, 255 255 255) / 0.12)',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
                        <span style={{ fontWeight: 600, fontSize: 13 }}>{pb.title}</span>
                        <span className={`agent-tag ${pb.preferred_mode === 'browser_cdp' ? 'mcp' : 'vision'}`}>
                          {pb.preferred_mode === 'browser_cdp' ? 'Chrome CDP' : 'Vision'}
                        </span>
                        <span className="agent-tag" style={{ fontWeight: 400 }}>
                          {pb.platform === 'android' ? 'Từ điện thoại' : pb.source === 'imported' ? 'Đã nạp' : 'Tự học'}
                        </span>
                      </div>
                      <div style={{ display: 'flex', gap: 6, flexShrink: 0 }}>
                        {pb.platform === 'android' ? (
                          <button
                            className="mini-btn peach"
                            title="Kĩ Năng điện thoại chỉ chạy trên điện thoại"
                            onClick={() => handleRunOnPhone(pb)}
                          >
                            <Play size={12} /> Chạy trên điện thoại
                          </button>
                        ) : (
                          <button
                            className="mini-btn peach"
                            onClick={() => {
                              onClose();
                              onRunPlaybook?.(pb);
                            }}
                          >
                            <Play size={12} /> Chạy ngay
                          </button>
                        )}
                        <button className="mini-btn danger" onClick={() => handleDeletePlaybook(pb.id)} title="Xóa skill">
                          <Trash2 size={13} />
                        </button>
                      </div>
                    </div>
                    {pb.steps?.length > 0 && (
                      <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .74)', lineHeight: 1.45 }}>
                        {pb.steps.slice(0, 3).map((st, idx) => (
                          <div key={idx}>• {st}</div>
                        ))}
                      </div>
                    )}
                    {pb.fallback_notes && (
                      <div style={{ fontSize: 11, color: 'var(--p-fbbc94, #fbbc94)' }}>
                        Dự phòng: {pb.fallback_notes}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </>
          )}

          {tab === 'daily' && (
            <DailyPlaybooksCard
              onRun={(pb) => {
                onClose();
                onRunPlaybook?.(pb);
              }}
            />
          )}
          {tab === 'mobile' && <MobileBridgeCard playbooks={playbooks} onConfigChange={onConfigChange} lightInk={config.settings.theme_pack === 'lumi' ? lumi.lightInk : null} />}

          {tab === 'keyroles' && <KeyRolesCard config={config} onPatch={handleSettingPatch} />}
          {tab === 'update' && <UpdateCard />}
          {tab === 'logs' && <LogList sessions={logSessions} onOpen={onOpenLog} />}

          {tab === 'mcp' && (
            <div className="s-card">
              <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
                <Server size={14} color="#34d399" /> Kết nối MCP Server (stdio)
              </div>
              <div className="grid-4">
                <input
                  className="s-input"
                  placeholder="Tên server"
                  value={mcpName}
                  onChange={(e) => setMcpName(e.target.value)}
                />
                <input
                  className="s-input"
                  placeholder="Command (npx/python)"
                  value={mcpCmd}
                  onChange={(e) => setMcpCmd(e.target.value)}
                />
                <input
                  className="s-input"
                  placeholder="Args..."
                  value={mcpArgs}
                  onChange={(e) => setMcpArgs(e.target.value)}
                />
                <button className="mini-btn peach" onClick={handleAddMcp}>
                  <Plus size={14} /> Thêm
                </button>
              </div>

              {(config.mcp_servers || []).map((srv) => (
                <div
                  key={srv.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 8,
                    padding: '8px 10px',
                    borderRadius: 10,
                    background: 'rgb(var(--ink, 255 255 255) / 0.06)',
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: 13 }}>{srv.name}</div>
                    <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', fontFamily: 'Consolas, monospace', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {srv.command} {srv.args}
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 6, flexShrink: 0 }}>
                    <button className="mini-btn success" onClick={() => handleTestMcp(srv)}>
                      <PlugZap size={12} /> Test
                    </button>
                    <button className="mini-btn danger" onClick={() => handleDeleteMcp(srv.id)}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
          {tab === 'memories' && (
            <>
            <div className="s-card">
              <div style={{ fontWeight: 600, fontSize: 13.5 }}>Tên người dùng</div>
              <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                Tên của bạn sẽ xuất hiện trong lời chào ngẫu nhiên ở màn hình chính và giúp AI xưng hô tự nhiên hơn khi trò chuyện.
              </div>
              <div className="s-row">
                <input
                  className="s-input"
                  placeholder="Nhập tên của bạn (vd: Quýt, Minh Anh...)"
                  value={userNameInput}
                  onChange={(e) => setUserNameInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      handleSettingPatch({ user_name: userNameInput.trim() }).then(() =>
                        setFeedback({ ok: true, text: userNameInput.trim() ? `Đã lưu tên người dùng: ${userNameInput.trim()}` : 'Đã xóa tên người dùng.' })
                      );
                    }
                  }}
                />
                <button
                  className="mini-btn peach"
                  onClick={async () => {
                    await handleSettingPatch({ user_name: userNameInput.trim() });
                    setFeedback({
                      ok: true,
                      text: userNameInput.trim()
                        ? `Đã lưu tên người dùng: ${userNameInput.trim()}`
                        : 'Đã xóa tên người dùng.',
                    });
                  }}
                >
                  Lưu tên
                </button>
              </div>
            </div>
            <div className="s-card">
              <div style={{ fontWeight: 600, fontSize: 13.5 }}>Bộ nhớ dài hạn và Ngữ cảnh cá nhân</div>
              <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                AI sẽ luôn đọc bộ nhớ này trước mỗi tác vụ (ví dụ: định dạng báo cáo, lưu ý từng trang web, thói quen làm việc). Bạn cũng có thể nói trong chat &quot;Lần sau nhớ...&quot; để AI tự lưu.
              </div>
              <div className="s-row">
                <select
                  className="s-select"
                  style={{ maxWidth: 180 }}
                  value={memCategory}
                  onChange={(e) => setMemCategory(e.target.value)}
                >
                  <option value="preference">Quy tắc / Sở thích</option>
                  <option value="site_note">Lưu ý trang web</option>
                  <option value="fact">Thông tin cá nhân</option>
                </select>
                <input
                  className="s-input"
                  placeholder="Vd: Luôn tóm tắt tin AI thành 5 gạch đầu dòng tiếng Việt kèm link..."
                  value={memContent}
                  onChange={(e) => setMemContent(e.target.value)}
                />
                <button className="mini-btn success" onClick={handleAddMemory}>
                  <Plus size={13} /> Lưu
                </button>
              </div>
              {memories.length === 0 ? (
                <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>Chưa có ghi nhớ nào.</div>
              ) : (
                memories.map((m) => (
                  <div
                    key={m.id}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 10,
                      padding: '8px 10px',
                      borderRadius: 10,
                      background: 'rgb(var(--ink, 255 255 255) / 0.06)',
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <span
                        style={{
                          fontSize: 10.5,
                          padding: '2px 7px',
                          borderRadius: 999,
                          background: 'rgba(56,189,248,0.2)',
                          color: 'var(--p-7dd3fc, #7dd3fc)',
                          marginRight: 8,
                        }}
                      >
                        {m.category === 'site_note' ? 'Web' : m.category === 'fact' ? 'Thông tin' : 'Quy tắc'}
                      </span>
                      <span style={{ fontSize: 12.5 }}>{m.content}</span>
                    </div>
                    <button className="mini-btn danger" onClick={() => handleDeleteMemory(m.id)}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                ))
              )}
            </div>
            <BackupRestoreCard
              onImported={async () => {
                if (onConfigChange) await onConfigChange();
                api.listMemories().then((r) => setMemories(r.memories || [])).catch(() => {});
                api.listPlaybooks().then((r) => setPlaybooks(r.playbooks || [])).catch(() => {});
                api.listSchedules().then((r) => setSchedules(r.schedules || [])).catch(() => {});
              }}
            />
            </>
          )}

          {tab === 'schedules' && (
            <div className="s-card">
              <div style={{ fontWeight: 600, fontSize: 13.5 }}>Lập lịch tự động và Theo dõi thư mục</div>
              <div style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                Agent tự chạy ngầm khi đến giờ hoặc khi có tệp mới tải về thư mục.
              </div>
              <div className="grid-2">
                <input
                  className="s-input"
                  placeholder="Tên lịch (vd: Quét tin AI sáng)"
                  value={schName}
                  onChange={(e) => setSchName(e.target.value)}
                />
                <select
                  className="s-select"
                  value={schType}
                  onChange={(e) => setSchType(e.target.value)}
                >
                  <option value="interval">Định kỳ mỗi N phút</option>
                  <option value="daily">Hàng ngày (giờ cố định)</option>
                  <option value="folder_watch">Khi có tệp mới trong thư mục</option>
                </select>
              </div>
              {schType === 'interval' && (
                <div className="s-row">
                  <span style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>Lặp lại mỗi (phút):</span>
                  <input
                    className="s-input"
                    type="number"
                    min={1}
                    max={1440}
                    style={{ maxWidth: 120 }}
                    value={schInterval}
                    onChange={(e) => setSchInterval(e.target.value)}
                  />
                </div>
              )}
              {schType === 'daily' && (
                <div className="s-row">
                  <span style={{ fontSize: 12, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>Giờ chạy hàng ngày (HH:MM):</span>
                  <input
                    className="s-input"
                    type="time"
                    style={{ maxWidth: 140 }}
                    value={schDailyTime}
                    onChange={(e) => setSchDailyTime(e.target.value)}
                  />
                </div>
              )}
              {schType === 'folder_watch' && (
                <input
                  className="s-input"
                  placeholder="Đường dẫn thư mục theo dõi (để trống = Downloads)"
                  value={schWatchPath}
                  onChange={(e) => setSchWatchPath(e.target.value)}
                />
              )}
              <textarea
                className="s-input"
                rows={3}
                style={{ width: '100%', resize: 'vertical' }}
                placeholder="Nhập nhiệm vụ để Agent tự động thực hiện..."
                value={schPrompt}
                onChange={(e) => setSchPrompt(e.target.value)}
              />
              <div>
                <button className="mini-btn success" onClick={handleCreateSchedule}>
                  <Plus size={13} /> Tạo lịch tự động
                </button>
              </div>

              {schedules.map((sch) => (
                <div
                  key={sch.id}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 10,
                    padding: '9px 11px',
                    borderRadius: 10,
                    background: 'rgb(var(--ink, 255 255 255) / 0.06)',
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: 13 }}>
                      {sch.name}{' '}
                      <span style={{ fontSize: 11, fontWeight: 400, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>
                        ({sch.trigger_type === 'daily' ? `Hàng ngày ${sch.daily_time}` : sch.trigger_type === 'folder_watch' ? `Theo dõi ${sch.watch_path}` : `Mỗi ${sch.interval_minutes} phút`})
                      </span>
                    </div>
                    <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {sch.prompt}
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 6, flexShrink: 0, alignItems: 'center' }}>
                    <input
                      type="checkbox"
                      checked={Boolean(sch.enabled)}
                      onChange={() => handleToggleSchedule(sch)}
                      title="Bật / Tắt lịch"
                    />
                    <button className="mini-btn success" onClick={() => handleRunScheduleNow(sch.id)}>
                      <Play size={12} /> Chạy thử
                    </button>
                    <button className="mini-btn danger" onClick={() => handleDeleteSchedule(sch.id)}>
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}


          {tab === 'usage' && (() => {
            const sum = usageData?.summary || {
              total_keys: 0,
              active_keys: 0,
              quota_exceeded_keys: 0,
              total_calls_all_keys: 0,
              total_free_all_keys: 0,
              total_paid_all_keys: 0,
              today_calls_all_keys: 0,
              today_free_all_keys: 0,
              today_paid_all_keys: 0,
            };
            const days = usageData?.last_7_days || [];
            const maxDay = Math.max(1, ...days.map((d) => d.total || 0));
            const keysList = usageData?.keys || [];
            const modelsList = (usageData?.models || []).filter((m) =>
              usageFilter === 'free' ? m.is_free : usageFilter === 'paid' ? !m.is_free : true
            );

            async function handleChangeKeyTier(provider, keyId, tier) {
              try {
                const res = await api.patchKey(provider, keyId, { billing_tier: tier });
                if (res?.config) onConfigChange(res.config);
                await loadUsage();
              } catch (err) {
                setFeedback({ ok: false, text: err.message });
              }
            }

            async function handleResetUsage() {
              try {
                const res = await api.resetUsage();
                if (res?.ok) setUsageData(res);
                setFeedback({ ok: true, text: 'Đã đặt lại bộ đếm hạn mức.' });
              } catch (err) {
                setFeedback({ ok: false, text: err.message });
              }
            }

            return (
              <>
                <div className="s-card" style={{ gap: 12 }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10 }}>
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600, fontSize: 13.5 }}>
                        <BarChart3 size={15} color="#7dd3fc" />
                        <span>Tổng quan hạn mức và lượt gọi API</span>
                      </div>
                      <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 2 }}>
                        Tự động ghi nhận sau mỗi lượt gọi Chat, Suy nghĩ, Tìm kiếm, Agent và Tạo ảnh · Lưu bền vững
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: 6 }}>
                      <button className="mini-btn" onClick={loadUsage} disabled={usageLoading}>
                        <RefreshCw size={12} className={usageLoading ? 'spin-icon' : ''} /> Làm mới
                      </button>
                      <button className="mini-btn danger" onClick={handleResetUsage}>
                        <Trash2 size={12} /> Đặt lại
                      </button>
                    </div>
                  </div>

                  <div className="quota-kpi-grid">
                    <div className="quota-kpi-card">
                      <span className="quota-kpi-label">Tổng lượt gọi (Tất cả Key)</span>
                      <strong className="quota-kpi-val">{sum.total_calls_all_keys}</strong>
                      <span className="quota-kpi-sub">
                        Free: <b>{sum.total_free_all_keys}</b> · Trả phí: <b>{sum.total_paid_all_keys}</b>
                      </span>
                    </div>
                    <div className="quota-kpi-card accent-free">
                      <span className="quota-kpi-label">Tổng lượt Free hôm nay</span>
                      <strong className="quota-kpi-val">{sum.today_free_all_keys}</strong>
                      <span className="quota-kpi-sub">
                        Tổng hôm nay: <b>{sum.today_calls_all_keys}</b> ({usageData?.today_date || 'Hôm nay'})
                      </span>
                    </div>
                    <div className="quota-kpi-card accent-paid">
                      <span className="quota-kpi-label">Tổng lượt Trả phí</span>
                      <strong className="quota-kpi-val">{sum.total_paid_all_keys}</strong>
                      <span className="quota-kpi-sub">
                        Hôm nay: <b>{sum.today_paid_all_keys}</b> lượt trả phí
                      </span>
                    </div>
                    <div className="quota-kpi-card">
                      <span className="quota-kpi-label">API Key đang có</span>
                      <strong className="quota-kpi-val">{sum.active_keys}/{sum.total_keys}</strong>
                      <span className="quota-kpi-sub">
                        {sum.quota_exceeded_keys > 0
                          ? `${sum.quota_exceeded_keys} key đang hết quota`
                          : 'Tất cả key sẵn sàng'}
                      </span>
                    </div>
                  </div>

                  {days.length > 0 && (
                    <div className="quota-7d-wrap">
                      <div className="quota-7d-head">
                        <span>Lưu lượng 7 ngày gần nhất</span>
                        <span className="quota-legend">
                          <i><span className="dot free" /> Free</i>
                          <i><span className="dot paid" /> Trả phí</i>
                        </span>
                      </div>
                      <div className="quota-7d-bars">
                        {days.map((d) => {
                          const freeH = Math.round(((d.free || 0) / maxDay) * 100);
                          const paidH = Math.round(((d.paid || 0) / maxDay) * 100);
                          return (
                            <div key={d.date} className="quota-day-col" title={`${d.date}: Free ${d.free}, Trả phí ${d.paid}`}>
                              <span className="quota-day-num">{d.total || ''}</span>
                              <div className="quota-bar-track">
                                {paidH > 0 && <div className="quota-bar-seg paid" style={{ height: `${paidH}%` }} />}
                                {freeH > 0 && <div className="quota-bar-seg free" style={{ height: `${freeH}%` }} />}
                              </div>
                              <span className="quota-day-lbl">{d.label}</span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>

                <div className="s-card" style={{ gap: 10 }}>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>
                    Chi tiết từng API Key và Model trong key ({keysList.length} key)
                  </div>
                  {keysList.length === 0 ? (
                    <div style={{ fontSize: 12.5, opacity: 0.65 }}>
                      Chưa có API key nào. Thêm key ở tab API Key và Model để theo dõi hạn mức.
                    </div>
                  ) : (
                    <div className="quota-key-list">
                      {keysList.map((k) => {
                        const uid = `${k.provider}:${k.key_id}`;
                        const isOpen = expandedUsageKey === uid;
                        return (
                          <div key={uid} className="quota-key-item">
                            <div className="quota-key-row" onClick={() => setExpandedUsageKey(isOpen ? null : uid)}>
                              <div className="quota-key-main">
                                <ChevronRight size={14} className={`quota-chev ${isOpen ? 'open' : ''}`} />
                                <div>
                                  <div className="quota-key-name">
                                    <span>{k.label}</span>
                                    <span className="quota-prov-pill">{k.provider.toUpperCase()}</span>
                                    <span className="quota-mask">{k.masked_key}</span>
                                    {k.status === 'quota_exceeded' && (
                                      <span className="quota-tier-badge warn">Hết quota</span>
                                    )}
                                  </div>
                                  <div className="quota-key-sub">
                                    Tổng: <b>{k.total}</b> (Free <b>{k.free}</b> · Trả phí <b>{k.paid}</b>) · Hôm nay: Free <b>{k.today_free}</b> · Trả phí <b>{k.today_paid}</b> · {k.models_count} model
                                  </div>
                                </div>
                              </div>
                              <div className="quota-key-right" onClick={(e) => e.stopPropagation()}>
                                {k.key_id === 'no_key_free' ? (
                                  <span className="quota-tier-badge free" style={{ padding: '4px 9px', fontSize: 11 }}>
                                    Miễn phí · No Key
                                  </span>
                                ) : (
                                  <select
                                    className="quota-tier-select"
                                    value={k.billing_tier || 'auto'}
                                    onChange={(e) => handleChangeKeyTier(k.provider, k.key_id, e.target.value)}
                                    title="Phân loại gói cước của API Key này"
                                  >
                                    <option value="auto">Tự động (theo model)</option>
                                    <option value="free">Key Free</option>
                                    <option value="paid">Key Trả phí</option>
                                  </select>
                                )}
                              </div>
                            </div>

                            {isOpen && (
                              <div className="quota-key-models">
                                <div className="quota-model-tbl-head">
                                  <span>Model trong key</span>
                                  <span>Loại</span>
                                  <span>Hôm nay</span>
                                  <span>Free</span>
                                  <span>Trả phí</span>
                                  <span>Tổng</span>
                                </div>
                                {k.models.map((m) => (
                                  <div key={m.model} className={`quota-model-row ${m.total === 0 ? 'idle' : ''}`}>
                                    <span className="quota-model-name" title={m.model}>{m.model}</span>
                                    <span>
                                      <span className={`quota-tier-badge ${m.is_free ? 'free' : 'paid'}`}>
                                        {m.is_free ? 'FREE' : 'TRẢ PHÍ'}
                                      </span>
                                    </span>
                                    <span>{m.today_total}</span>
                                    <span>{m.free}</span>
                                    <span>{m.paid}</span>
                                    <span><b>{m.total}</b></span>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div className="s-card" style={{ gap: 10 }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
                    <div style={{ fontWeight: 600, fontSize: 13 }}>
                      Số lượt gọi theo từng Model ({modelsList.length})
                    </div>
                    <div style={{ display: 'flex', gap: 5 }}>
                      {[
                        { id: 'all', label: 'Tất cả' },
                        { id: 'free', label: 'Free' },
                        { id: 'paid', label: 'Trả phí' },
                      ].map((f) => (
                        <button
                          key={f.id}
                          className={`mini-btn ${usageFilter === f.id ? 'peach' : ''}`}
                          onClick={() => setUsageFilter(f.id)}
                        >
                          {f.label}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="quota-model-tbl">
                    <div className="quota-model-tbl-head global">
                      <span>Model</span>
                      <span>Hãng</span>
                      <span>Loại</span>
                      <span>Hôm nay</span>
                      <span>Tổng lượt</span>
                    </div>
                    {modelsList.slice(0, 60).map((m) => (
                      <div key={`${m.provider}/${m.model}`} className={`quota-model-row global ${m.total === 0 ? 'idle' : ''}`}>
                        <span className="quota-model-name" title={m.model}>{m.model}</span>
                        <span style={{ opacity: 0.72, fontSize: 11.5 }}>{m.provider.toUpperCase()}</span>
                        <span>
                          <span className={`quota-tier-badge ${m.is_free ? 'free' : 'paid'}`}>
                            {m.is_free ? 'FREE' : 'TRẢ PHÍ'}
                          </span>
                        </span>
                        <span>{m.today_total}</span>
                        <span><b>{m.total}</b></span>
                      </div>
                    ))}
                  </div>
                </div>
              </>
            );
          })()}

          {tab === 'appearance' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div className="role-card">
                <div style={{ fontWeight: 600, fontSize: 13.5, marginBottom: 8 }}>Bộ giao diện</div>
                <div className="mode-choice-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))' }}>
                  <button
                    type="button"
                    className={`mode-choice-card ${lumiOn ? 'active' : ''}`}
                    onClick={() => handleSettingPatch({ theme_pack: 'lumi' })}
                  >
                    <div style={{ fontWeight: 600, fontSize: 13 }}>Lumi</div>
                    <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 3 }}>
                      Nền trắng, có trợ lý Lumi
                    </div>
                  </button>
                  <button
                    type="button"
                    className={`mode-choice-card ${config.settings?.theme_pack === 'classic' ? 'active' : ''}`}
                    onClick={() => handleSettingPatch({ theme_pack: 'classic' })}
                  >
                    <div style={{ fontWeight: 600, fontSize: 13 }}>Cổ điển</div>
                    <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 3 }}>
                      Nền hồ hoàng hôn đồng nhất
                    </div>
                  </button>
                  <button
                    type="button"
                    className={`mode-choice-card ${config.settings?.theme_pack === 'studio_trio' ? 'active' : ''}`}
                    onClick={() => handleSettingPatch({ theme_pack: 'studio_trio' })}
                  >
                    <div style={{ fontWeight: 600, fontSize: 13 }}>Studio 5 chế độ</div>
                    <div style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 3 }}>
                      Terranova · ConSentinel · LŪMEN · Design World · Equilibrium
                    </div>
                  </button>
                </div>
              </div>

              {lumiOn ? (
              <div className="role-card">
                <div style={{ fontWeight: 600, fontSize: 13.5, marginBottom: 8 }}>Màu giao diện</div>
                <div className="mode-choice-grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
                  {LUMI_LOOKS.map((l) => (
                    <button key={l.id} type="button" className={`mode-choice-card ${lumi.look === l.id ? 'active' : ''}`} onClick={() => pickLook(l.id)}>
                      <div style={{ fontWeight: 600, fontSize: 12.5 }}>{l.name}</div>
                      <div style={{ fontSize: 11, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 2 }}>{l.desc}</div>
                    </button>
                  ))}
                </div>
                <div style={{ fontWeight: 600, fontSize: 13.5, margin: '14px 0 8px' }}>Hình nền</div>
                <div className="lumi-wp-grid">
                  {LUMI_WALLPAPERS.map((w) => (
                    <button key={w.id} type="button" className={lumi.auto === 'off' && lumi.wallpaper.id === w.id ? 'active' : ''} aria-pressed={lumi.auto === 'off' && lumi.wallpaper.id === w.id} onClick={() => handleSettingPatch({ lumi_wallpaper: w.id, lumi_wallpaper_auto: 'off' })}>
                      <span style={{ background: w.css }} />
                      {w.name}
                    </button>
                  ))}
                </div>
                <LookChoice title="Tự đổi hình nền" items={WALLPAPER_AUTO} value={lumi.auto} onPick={(id) => handleSettingPatch({ lumi_wallpaper_auto: id })} />
                <LookChoice title="Màu mắt Lumi" items={LUMI_EYES} value={lumi.eyes} onPick={(id) => { sound.sfx('blink'); handleSettingPatch({ lumi_eyes: id }); }} />
              </div>
              ) : (
              <div className="role-card">
                <div style={{ fontWeight: 600, fontSize: 13.5, marginBottom: 8 }}>Chất liệu kính</div>
                <div className="mode-choice-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(145px, 1fr))' }}>
                  {[
                    { id: 'video', name: 'Video nền', desc: 'Hồ hoàng hôn' },
                    { id: 'acrylic', name: 'Xuyên Desktop', desc: 'Nhìn xuyên cửa sổ', win11: true },
                    { id: 'crystal', name: 'Kính Trong', desc: 'Trong suốt sắc nét', win11: true },
                    { id: 'frosted', name: 'Kính Mờ', desc: 'Mờ dịu mắt', win11: true },
                    { id: 'smoked', name: 'Kính Khói', desc: 'Tối, tương phản cao' },
                  ].filter((mat) => !mat.win11 || supportsSeeThroughGlass()).map((mat) => {
                    const active = effectiveMaterial(config.settings?.glass_material) === mat.id;
                    return (
                      <button
                        key={mat.id}
                        className={`mode-choice-card ${active ? 'active' : ''}`}
                        onClick={() => handleSettingPatch({ glass_material: mat.id })}
                      >
                        <div style={{ fontWeight: 600, fontSize: 12.5 }}>{mat.name}</div>
                        <div style={{ fontSize: 11, color: 'rgb(var(--ink, 255 255 255) / .78)', marginTop: 2 }}>{mat.desc}</div>
                      </button>
                    );
                  })}
                </div>
                {!supportsSeeThroughGlass() && (
                  <div className="win10-note">
                    Máy đang chạy {getSystemInfo()?.osLabel || 'Windows 10'}: các kiểu kính trong suốt nhìn xuyên Desktop
                    (Xuyên Desktop · Kính Trong · Kính Mờ) cần Windows 11 22H2 trở lên nên đã được ẩn để chữ luôn dễ đọc.
                  </div>
                )}
              </div>
              )}

              <div className="role-card" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>Độ đục cửa sổ</div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 190 }}>
                    <input
                      type="range"
                      min={70}
                      max={100}
                      value={config.settings?.glass_opacity ?? 100}
                      onChange={(e) => handleSettingPatch({ glass_opacity: Number(e.target.value) })}
                      style={{ flex: 1, accentColor: '#f49d70', cursor: 'pointer' }}
                    />
                    <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--p-fed7aa, #fed7aa)', minWidth: 38, textAlign: 'right' }}>
                      {config.settings?.glass_opacity ?? 100}%
                    </span>
                  </div>
                </div>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>Độ mờ kính</div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 190 }}>
                    <input
                      type="range"
                      min={4}
                      max={32}
                      value={config.settings?.glass_blur ?? 14}
                      onChange={(e) => handleSettingPatch({ glass_blur: Number(e.target.value) })}
                      style={{ flex: 1, accentColor: '#f49d70', cursor: 'pointer' }}
                    />
                    <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--p-fed7aa, #fed7aa)', minWidth: 38, textAlign: 'right' }}>
                      {config.settings?.glass_blur ?? 14}px
                    </span>
                  </div>
                </div>
              </div>

              <div className="role-card" style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer', gap: 12 }}>
                  <span style={{ fontWeight: 500, fontSize: 13 }}>Ghim luôn nổi trên cùng</span>
                  <input
                    type="checkbox"
                    checked={Boolean(config.settings?.glass_always_on_top)}
                    onChange={(e) => handleSettingPatch({ glass_always_on_top: e.target.checked })}
                  />
                </label>

                <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer', gap: 12 }}>
                  <span style={{ fontWeight: 500, fontSize: 13 }}>Viền khúc xạ ánh sáng</span>
                  <input
                    type="checkbox"
                    checked={config.settings?.glass_prismatic_rim !== false}
                    onChange={(e) => handleSettingPatch({ glass_prismatic_rim: e.target.checked })}
                  />
                </label>

                {!lumiOn && (
                <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', cursor: 'pointer', gap: 12 }}>
                  <span style={{ fontWeight: 500, fontSize: 13 }}>Âm thanh chạm pha lê</span>
                  <input
                    type="checkbox"
                    checked={config.settings?.glass_sound !== false}
                    onChange={(e) => handleSettingPatch({ glass_sound: e.target.checked })}
                  />
                </label>
                )}
              </div>

              {lumiOn && <SoundCard settings={config.settings} onPatch={handleSettingPatch} />}

              {lumiOn && (
                <div className="role-card lumi-sound">
                  <label className="lumi-sound-head">
                    <span>Lumi chào khi mở app</span>
                    <input type="checkbox" checked={config.settings?.intro_on_open !== false} onChange={(e) => handleSettingPatch({ intro_on_open: e.target.checked })} />
                  </label>
                  <button type="button" className="lumi-sound-more" onClick={onReplayTour}>Xem lại hướng dẫn 8 bước</button>
                </div>
              )}

              <div className="role-card" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, background: 'rgba(56, 189, 248, 0.12)', borderColor: 'rgba(125, 211, 252, 0.32)' }}>
                <span style={{ fontWeight: 600, fontSize: 12.5 }}>Glass Lens · Ctrl + Shift + G</span>
                <span style={{ fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .78)' }}>Chụp màn hình phía sau để hỏi AI</span>
              </div>
            </div>
          )}

          </div>
        </div>
      </div>
    </div>
  );
}