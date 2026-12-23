import React, { useEffect, useRef, useState } from 'react';
import {
  PanelLeft,
  Plus,
  Trash2,
  Clock,
  Shield,
  ChevronDown,
  Paperclip,
  FolderOpen,
  FileDown,
  ArrowUp,
  Square,
  Minus,
  Maximize2,
  Minimize2,
  X,
  User,
  Play,
  Pause,
  Settings,
  Bot,
  MessageCircle,
  ListChecks,
  Globe,
  Brain,
  Layout,
  Code2,
  Pin,
  ScanEye,
  Eye,
  Image as ImageIcon,
  Images,
  KeyRound,
  Download,
  Sparkles,
  Upload,
} from 'lucide-react';
import { api, buildMediaUrl, createAgentSocket } from './services/api';
import WaterCanvas from './components/WaterCanvas';
import ThemeBackdrop from './components/ThemeBackdrop';
import { initGlassMotion } from './utils/glassMotion';
import { effectiveMaterial } from './utils/system';
import Lumi from './lumi/Lumi';
import { LumiInInput } from './lumi/LumiFly';
import SendButton from './lumi/SendButton';
import { LumiBackdrop, LumiDock, LumiHome, LumiModeMenu, LumiPlusMenu } from './lumi/LumiParts';
import Intro, { nextIntro } from './lumi/Intro';
import ProblemCard from './lumi/ProblemCard';
import LogPanel from './lumi/LogPanel';
import { IDLE, clockText, desktopRunId, finished, isLive, reduceRun, sessionMode, syncRuns } from './runs.mjs';
import Tour from './lumi/Tour';
import { lumiSettings, useSlot } from './lumi/looks';
import { setLumiEyes } from './lumi/Lumi';
import LanMeet from './lumi/LanMeet';
import { sound, soundOptions } from './lumi/sound';
import SettingsModal from './components/SettingsModal';
import FloatingMiniBar from './components/FloatingMiniBar';
import LumiMiniBar from './lumi/LumiMiniBar';
import ChatSidebar, { ago } from './components/ChatSidebar';
import AtMentionMenu from './components/AtMentionMenu';
import MarkdownView from './components/MarkdownView';
import CanvasPanel from './components/CanvasPanel';
import { ImageGalleryDrawer, ImageLightbox } from './components/ImageGalleryDrawer';

const BG_VIDEO_URL =
  'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260826_124724_bc041163-d651-425f-aea3-2acc1efc2c96.mp4';

const TIME_PRESETS = [
  { label: '5 phút', sec: 300 },
  { label: '15 phút', sec: 900 },
  { label: '30 phút', sec: 1800 },
  { label: '60 phút', sec: 3600 },
  { label: 'Không giới hạn', sec: 0 }, // chỉ giao diện Lumi có nấc này
];

function genImgSrc(gi) {
  if (!gi) return '';
  if (gi.data_url) return gi.data_url;
  if (gi.src) return gi.src;
  return gi.url ? buildMediaUrl(gi.url) : '';
}

function formatDuration(sec) {
  const n = Math.max(0, Number(sec) || 0);
  if (n < 60) return `${n.toFixed(1)}s`;
  const m = Math.floor(n / 60);
  const r = Math.floor(n % 60);
  return `${m}m ${r}s`;
}

function playCrystalSound(enabled, freq = 1220, dur = 0.13) {
  if (!enabled) return;
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    if (!window.__glassAudioCtx) window.__glassAudioCtx = new AC();
    const ctx = window.__glassAudioCtx;
    if (ctx.state === 'suspended') ctx.resume();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(freq, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(freq * 1.18, ctx.currentTime + dur);
    gain.gain.setValueAtTime(0.0001, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.032, ctx.currentTime + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + dur);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + dur + 0.02);
  } catch (_) {}
}

const LUMI_HINTS = {
  chat: 'Hỏi Lumi bất cứ điều gì...',
  image_gen: 'Mô tả ảnh muốn tạo...',
  agent: 'Giao việc cho Lumi làm trên máy...',
  web_builder: 'Mô tả trang web muốn dựng...',
  code_studio: 'Mô tả đoạn mã cần viết...',
};

const HEADLINE_TEMPLATES = [
  (n) => (n ? `Bắt đầu công việc nào, ${n}` : 'Bắt đầu công việc nào'),
  (n) => (n ? `Chào ${n}, hôm nay làm gì trước nào?` : 'Hôm nay làm gì trước nào?'),
  (n) => (n ? `Sẵn sàng bứt tốc chưa, ${n}?` : 'Sẵn sàng bứt tốc chưa?'),
  (n) => (n ? `${n} cần mình xử lý việc gì?` : 'Bạn cần mình xử lý việc gì?'),
  (n) => (n ? `Chào ${n}, cùng bắt tay vào việc nhé` : 'Cùng bắt tay vào việc nhé'),
  (n) => (n ? `Ý tưởng mới nào đang chờ ${n}?` : 'Ý tưởng mới nào đang chờ bạn?'),
  (n) => (n ? `Hôm nay ${n} muốn tạo ra điều gì?` : 'Hôm nay bạn muốn tạo ra điều gì?'),
  (n) => (n ? `Mọi thứ đã sẵn sàng cho ${n}` : 'Mọi thứ đã sẵn sàng'),
  (n) => (n ? `${n} đang muốn khám phá điều gì?` : 'Bạn đang muốn khám phá điều gì?'),
  (n) => (n ? `Cứ giao việc khó cho mình nhé, ${n}` : 'Cứ giao việc khó cho mình nhé'),
  (n) => (n ? `Một ngày hiệu quả bắt đầu từ đây, ${n}` : 'Một ngày hiệu quả bắt đầu từ đây'),
  (n) => (n ? `${n} có kế hoạch gì cho hôm nay?` : 'Bạn có kế hoạch gì cho hôm nay?'),
  (n) => (n ? `Gõ ý tưởng của ${n} vào đây nhé` : 'Gõ ý tưởng của bạn vào đây nhé'),
  (n) => (n ? `Cùng giải quyết gọn gàng nào, ${n}` : 'Cùng giải quyết gọn gàng nào'),
  (n) => (n ? `${n} muốn bắt đầu từ đâu?` : 'Bạn muốn bắt đầu từ đâu?'),
  (n) => (n ? `Chào ${n}, mình đang lắng nghe đây` : 'Mình đang lắng nghe đây'),
  (n) => (n ? `Biến ý tưởng của ${n} thành hiện thực` : 'Biến ý tưởng thành hiện thực'),
  (n) => (n ? `Hỏi gì cũng được nhé, ${n}` : 'Hỏi gì cũng được nhé'),
  (n) => (n ? `Tập trung tối đa nào, ${n}` : 'Tập trung tối đa nào'),
  (n) => (n ? `${n} cần hỗ trợ nhanh việc gì?` : 'Bạn cần hỗ trợ nhanh việc gì?'),
  (n) => (n ? `Khởi động nhẹ nhàng thôi, ${n}` : 'Khởi động nhẹ nhàng thôi'),
  (n) => (n ? `Có dự án nào thú vị không, ${n}?` : 'Có dự án nào thú vị không?'),
  (n) => (n ? `Đặt mục tiêu và làm tới luôn, ${n}` : 'Đặt mục tiêu và làm tới luôn'),
  (n) => (n ? `Mình luôn sẵn sàng hỗ trợ ${n}` : 'Mình luôn sẵn sàng hỗ trợ bạn'),
  (n) => (n ? `Nào ${n}, thử một hướng mới xem sao` : 'Thử một hướng mới xem sao'),
  (n) => (n ? `Cần tìm nhanh hay làm sâu, ${n}?` : 'Cần tìm nhanh hay làm sâu?'),
  (n) => (n ? `Một cú chạm là xong việc, ${n}` : 'Một cú chạm là xong việc'),
  (n) => (n ? `Chào ${n}, mở màn thật mượt nhé` : 'Mở màn thật mượt nhé'),
  (n) => (n ? `${n} đang nghĩ tới điều gì?` : 'Bạn đang nghĩ tới điều gì?'),
  (n) => (n ? `Cùng tạo nên thứ thật xịn nào, ${n}` : 'Cùng tạo nên thứ thật xịn nào'),
  (n) => (n ? `Sẵn sàng đồng hành cùng ${n}` : 'Sẵn sàng đồng hành cùng bạn'),
];

function pickRandomHeadlineIdx(prevIdx = -1) {
  if (HEADLINE_TEMPLATES.length <= 1) return 0;
  let next = Math.floor(Math.random() * HEADLINE_TEMPLATES.length);
  if (next === prevIdx) {
    next = (next + 1 + Math.floor(Math.random() * (HEADLINE_TEMPLATES.length - 1))) % HEADLINE_TEMPLATES.length;
  }
  return next;
}

export default function App() {
  const [config, setConfig] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const [prompt, setPrompt] = useState('');
  const [voiceState, setVoiceState] = useState(''); // giữ nút gửi để nói: '' | 'listening' | 'writing'
  const [chatMode, setChatMode] = useState('agent');
  const [headlineIdx, setHeadlineIdx] = useState(() => pickRandomHeadlineIdx(-1));
  const [chatSearch, setChatSearch] = useState(false);
  const [chatThinking, setChatThinking] = useState(false);
  const [phones, setPhones] = useState([]);
  const settingsRef = useRef(null);
  const [activeArtifact, setActiveArtifact] = useState(null);
  const [attachedFile, setAttachedFile] = useState(null);
  const [refImages, setRefImages] = useState([]);
  const [imageAspect, setImageAspect] = useState('1:1');
  const [selectedFolder, setSelectedFolder] = useState(null);
  const [atMention, setAtMention] = useState({ open: false, query: '', startIdx: -1, endIdx: -1 });
  const [atItems, setAtItems] = useState([]);
  const [atIndex, setAtIndex] = useState(0);
  const [atLoading, setAtLoading] = useState(false);
  const [timePresetIdx, setTimePresetIdx] = useState(0);
  const [wsConnected, setWsConnected] = useState(false);

  // Mỗi phiên một trạng thái chạy riêng, xem runs.mjs. runsRef luôn mới nhất để đọc trong hàm nhận sự kiện.
  const [runs, setRuns] = useState({});
  const runsRef = useRef({});
  const activeIdRef = useRef(null);
  const sessionsRef = useRef([]);
  const [phaseElapsedSec, setPhaseElapsedSec] = useState(0);
  const [log, setLog] = useState(null); // nhật ký đang mở: { sid, entries }, entries là null khi đang tải
  const [trash, setTrash] = useState(null); // phiên vừa bấm xóa, còn hoàn tác được
  const isLumiRef = useRef(true);
  const lastSentRef = useRef({});

  const [pillMode, setPillMode] = useState(false);
  const [pillTransition, setPillTransition] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsTab, setSettingsTab] = useState('keys');
  const [toast, setToast] = useState('');
  const [lensOpen, setLensOpen] = useState(false);
  const [lensPrompt, setLensPrompt] = useState('');
  const [capturingScreen, setCapturingScreen] = useState(false);
  const [themeSwitching, setThemeSwitching] = useState(false);
  const [lumiFlash, setLumiFlash] = useState(null);
  const [intro, setIntro] = useState(null);
  const [touring, setTouring] = useState(false);
  const [themeMediaUrls, setThemeMediaUrls] = useState({});
  const [galleryOpen, setGalleryOpen] = useState(false);
  const [galleryImages, setGalleryImages] = useState([]);
  const [galleryDir, setGalleryDir] = useState('');
  const [galleryLoading, setGalleryLoading] = useState(false);
  const [lightboxItem, setLightboxItem] = useState(null);
  const [lightboxItems, setLightboxItems] = useState([]);
  const [dragOverCard, setDragOverCard] = useState(false);

  const socketRef = useRef(null);
  const feedEndRef = useRef(null);
  const fileInputRef = useRef(null);
  const composerRef = useRef(null);
  const lumiFlashTimerRef = useRef(null);
  const phonesRef = useRef(0);
  const refInputRef = useRef(null);
  const classicVidRef = useRef(null);
  const dragDepthRef = useRef(0);
  const toastTimerRef = useRef(null);
  const pillModeRef = useRef(false);
  const pillAnimTimerRef = useRef(null);

  const activeSession = sessions.find((s) => s.id === activeSessionId) || null;
  const messages = activeSession?.messages || [];
  const hasMessages = messages.length > 0;
  activeIdRef.current = activeSessionId;
  sessionsRef.current = sessions;

  // Thanh Mini-Bar nổi luôn nói về việc đang điều khiển máy tính, cửa sổ chính nói về phiên đang mở.
  const runId = (pillMode && desktopRunId(runs)) || activeSessionId;
  const run = runs[runId] || IDLE;
  const { status: agentStatus, mode: activeRunMode, text: statusText, phase: activePhase, phaseTs: phaseStartTs, approval: pendingApproval, quota: quotaInfo, problem } = run;
  const isRunning = isLive(run);

  function setRun(sid, next) {
    if (!sid) return;
    runsRef.current = { ...runsRef.current, [sid]: next };
    setRuns(runsRef.current);
  }
  const patchRun = (sid, patch) => setRun(sid, { ...(runsRef.current[sid] || IDLE), ...patch });
  /** Sau khi chờ backend: lượt chạy có thể đã xong trong lúc chờ, khi đó giữ nguyên. */
  const patchLive = (sid, patch) => { if (isLive(runsRef.current[sid])) patchRun(sid, patch); };
  const titleOf = (sid) => sessionsRef.current.find((s) => s.id === sid)?.title || 'Một phiên khác';

  function openSession(sid) {
    activeIdRef.current = sid;
    setActiveSessionId(sid);
    if (runsRef.current[sid]?.unseen) patchRun(sid, { unseen: false });
  }

  /** Danh sách từ backend; phiên đang chạy giữ bản trên màn hình vì câu trả lời viết dở chưa được lưu. */
  function takeSessions(list) {
    setSessions((prev) => (list || []).map((s) => (isLive(runsRef.current[s.id]) && prev.find((x) => x.id === s.id)) || s));
  }

  /** Bỏ dấu "đang viết" của những tin còn dở khi lượt chạy đã kết thúc. */
  function settleMessages(ids) {
    setSessions((prev) => prev.map((s) => (
      !ids.includes(s.id) || !(s.messages || []).some((m) => m.streaming) ? s : {
        ...s,
        messages: s.messages
          .filter((m) => !(m.streaming && !String(m.content || '').trim()))
          .map((m) => (m.streaming ? { ...m, streaming: false } : m)),
      }
    )));
  }

  /** Báo của Windows khi người dùng đang ở app khác; electron tự bỏ qua nếu cửa sổ đang được nhìn. */
  function notify(sessionId, title, body) {
    if (settingsRef.current?.notify_done === false) return;
    window.glassElectron?.notify?.({ title, body: `“${titleOf(sessionId)}”${body ? `: ${body}` : ''}`, sessionId });
  }

  /** Nét mặt thoáng qua của Lumi, ví dụ cười khi xong việc. */
  function flashLumi(mood, ms) {
    setLumiFlash(mood);
    clearTimeout(lumiFlashTimerRef.current);
    lumiFlashTimerRef.current = setTimeout(() => setLumiFlash(null), ms);
  }

  /** Tiếng báo xong: việc càng dài thì đoạn kết càng dài. */
  function playFinished(done) {
    const sec = done.startTs ? (Date.now() - done.startTs) / 1000 : 0;
    if (done.mode !== 'agent') {
      sound.sfx('done');
      return;
    }
    sound.stopMusic();
    if (sec < 60) sound.sfx('done');
    else if (sec < 300) sound.sfx('celebrate_long');
    else sound.track('sunset');
  }

  /** Tiếng của giao diện Lumi; giao diện gốc vẫn dùng tiếng chạm pha lê như trước (bỏ trống `freq` là im lặng). */
  function cue(id, freq, dur) {
    if (isLumi) sound.sfx(id);
    else if (freq) playCrystalSound(glassSound, freq, dur);
  }

  function showToast(text) {
    setToast(text);
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(''), 3200);
  }

  async function refreshThemeMedia() {
    try {
      const res = await api.getThemeMedia();
      if (res?.items) {
        const next = {};
        Object.entries(res.items).forEach(([k, v]) => {
          if (v?.cached && v?.local_path) {
            next[k] = buildMediaUrl(v.local_path);
          }
        });
        setThemeMediaUrls(next);
      }
    } catch (_) {}
  }

  async function refreshGallery() {
    setGalleryLoading(true);
    try {
      const res = await api.listGalleryImages();
      if (res?.ok) {
        const mapped = (res.images || []).map((img) => ({
          ...img,
          src: buildMediaUrl(img.url),
        }));
        setGalleryImages(mapped);
        setGalleryDir(res.dir || '');
      }
    } catch (_) {
    } finally {
      setGalleryLoading(false);
    }
  }

  async function refreshBootstrap() {
    try {
      const [cfg, sessRes] = await Promise.all([api.getConfig(), api.listSessions()]);
      setConfig(cfg);
      const list = sessRes.sessions || [];
      setSessions(list);
      const idx = TIME_PRESETS.findIndex((t) => t.sec === cfg.settings?.default_time_limit_sec);
      if (idx >= 0) setTimePresetIdx(idx);
      refreshThemeMedia();
      refreshGallery();
      api.mobileStatus().then((r) => setPhones(r.clients || [])).catch(() => {}); // cầu nối điện thoại có thể đang tắt
    } catch (_) {
      // Backend may still be booting; WebSocket reconnect will re-trigger
    }
  }

  function appendMessageToSession(sessionId, msg) {
    setSessions((prev) =>
      prev.map((s) => (s.id === sessionId ? { ...s, messages: [...(s.messages || []), msg] } : s))
    );
  }

  useEffect(() => {
    refreshBootstrap();
  }, []);

  useEffect(() => initGlassMotion(), []);

  useEffect(() => {
    if (wsConnected && !config) {
      refreshBootstrap();
    }
  }, [wsConnected, config]);

  useEffect(() => {
    const sock = createAgentSocket(
      (evt) => {
        const runSid = evt.session_id;
        const before = runsRef.current[runSid] || IDLE;
        const here = runSid === activeIdRef.current;
        if (runSid && !evt.busy) {
          const next = reduceRun(before, evt, Date.now());
          if (next !== before) setRun(runSid, next);
        }
        if (evt.type === 'agent_message') {
          const sid = evt.session_id;
          appendMessageToSession(sid, {
            role: 'assistant',
            agent: evt.agent || 'coord',
            agentName: evt.agentName || 'Điều phối',
            target: evt.target || '',
            model: evt.model || '',
            indent: Boolean(evt.indent),
            content: evt.content || '',
            screenshot: evt.screenshot || null,
            thinking: evt.thinking || null,
            artifact: evt.artifact || null,
            generated_image: evt.generated_image || null,
            ts: evt.ts || Date.now(),
          });
          if (evt.artifact && here) {
            setActiveArtifact(evt.artifact);
          }
          if (evt.generated_image) {
            refreshGallery();
          }
        } else if (evt.type === 'message_stream_start' && evt.message) {
          const sid = evt.session_id;
          setSessions((prev) =>
            prev.map((s) =>
              s.id === sid
                ? { ...s, messages: [...(s.messages || []), { ...evt.message, role: 'assistant', streaming: true }] }
                : s
            )
          );
        } else if (evt.type === 'message_stream_delta' && evt.id) {
          const sid = evt.session_id;
          setSessions((prev) =>
            prev.map((s) =>
              s.id === sid
                ? {
                    ...s,
                    messages: (s.messages || []).map((m) =>
                      m.id === evt.id ? { ...m, content: (m.content || '') + (evt.delta || '') } : m
                    ),
                  }
                : s
            )
          );
        } else if (evt.type === 'message_stream_reset' && evt.id) {
          // backend switched to another key/model mid-answer: drop the partial text of the failed attempt
          const sid = evt.session_id;
          setSessions((prev) =>
            prev.map((s) =>
              s.id === sid
                ? { ...s, messages: (s.messages || []).map((m) => (m.id === evt.id ? { ...m, content: '' } : m)) }
                : s
            )
          );
        } else if (evt.type === 'message_stream_abort' && evt.id) {
          const sid = evt.session_id;
          setSessions((prev) =>
            prev.map((s) =>
              s.id === sid ? { ...s, messages: (s.messages || []).filter((m) => m.id !== evt.id) } : s
            )
          );
        } else if (evt.type === 'message_stream_end' && evt.message) {
          const sid = evt.session_id;
          const finalMsg = { ...evt.message, role: 'assistant', streaming: false };
          setSessions((prev) =>
            prev.map((s) => {
              if (s.id !== sid) return s;
              const list = s.messages || [];
              const exists = list.some((m) => m.id === finalMsg.id);
              return {
                ...s,
                messages: exists
                  ? list.map((m) => (m.id === finalMsg.id ? finalMsg : m))
                  : [...list, finalMsg],
              };
            })
          );
          if (evt.message.artifact && here) {
            setActiveArtifact(evt.message.artifact);
          }
        } else if (evt.type === 'plan_created') {
          if (evt.minimize_to_pill && !pillModeRef.current) {
            togglePillMode(true);
          }
        } else if (evt.type === 'run_started') {
          const runMode = evt.chat_mode || 'agent';
          if (runMode === 'agent') sound.track('cyber');
          if (runMode === 'agent' && evt.auto_minimize_to_pill !== false && !pillModeRef.current) {
            togglePillMode(true);
          }
          if (!sessionsRef.current.some((s) => s.id === runSid)) {
            // Điện thoại hoặc lịch vừa mở một phiên mới; đang ở màn hình chính thì mở luôn cho thấy tiến độ.
            api.listSessions().then((r) => {
              takeSessions(r.sessions);
              if (!activeIdRef.current) openSession(runSid);
            }).catch(() => {});
          }
        } else if (evt.type === 'log_added') {
          setLog((cur) => (cur?.sid === runSid && cur.entries ? { ...cur, entries: [...cur.entries, ...evt.entries] } : cur));
        } else if (evt.type === 'timer_tick') {
          if (evt.remaining_sec > 0 && evt.remaining_sec <= 5) sound.sfx('timer_tick');
        } else if (evt.type === 'status' && evt.guard) {
          sound.sfx(evt.guard.kind === 'red' ? 'red' : 'pause');
          notify(runSid, 'Lumi đang chờ bạn', evt.guard.title);
          if (!here && !pillModeRef.current) showToast(`“${titleOf(runSid)}”: ${evt.guard.title}.`);
        } else if (evt.type === 'approval_required') {
          sound.sfx('ask');
          notify(runSid, 'Lumi cần bạn duyệt', evt.description || evt.request?.description || '');
          if (!here && !pillModeRef.current) showToast(`“${titleOf(runSid)}” đang chờ bạn duyệt.`);
        } else if (evt.type === 'quota_paused') {
          if (!before.problem?.retrying) sound.sfx('pause');
          if (!isLumiRef.current || !evt.problem) showToast(evt.message || 'Hết quota API — hãy đổi key trong Cài đặt.');
          else if (!here && !before.problem?.retrying) showToast(`“${titleOf(runSid)}”: ${evt.problem.title}.`);
        } else if (evt.type === 'ai_recovered') {
          sound.sfx('sigh_relief');
          if (here) flashLumi('smile', 1600);
        } else if (evt.type === 'run_finished') {
          if (!before.broken && !evt.error) {
            notify(runSid, 'Lumi đã làm xong', '');
            if (here) flashLumi('done', 6000);
            else {
              patchRun(runSid, { unseen: true });
              showToast(`Đã xong: “${titleOf(runSid)}”.`);
            }
            playFinished(before);
          } else if (before.mode === 'agent') {
            sound.stopMusic();
            notify(runSid, 'Việc đã dừng giữa chừng', '');
          }
          settleMessages([runSid]);
          const finishedWithIssue = Boolean(evt.error || evt.status === 'error');
          if (pillModeRef.current && before.mode === 'agent' && !finishedWithIssue) {
            togglePillMode(false);
          }
          api.listSessions().then((r) => takeSessions(r.sessions)).catch(() => {});
        } else if (evt.type === 'theme_media_cached' && evt.key && evt.local_path) {
          setThemeMediaUrls((prev) => ({
            ...prev,
            [evt.key]: buildMediaUrl(evt.local_path),
          }));
        } else if (typeof evt.type === 'string' && evt.type.startsWith('mobile_')) {
          window.dispatchEvent(new CustomEvent('glass-mobile', { detail: evt }));
          if (evt.type === 'mobile_status') {
            const phones = (evt.clients || []).length;
            if (phones > phonesRef.current) sound.sfx('lan_sync');
            phonesRef.current = phones;
            setPhones(evt.clients || []);
          }
        } else if (evt.type === 'state_sync' && evt.state) {
          // Kết nối lại với backend (vd. backend vừa khởi động lại): đồng bộ trạng thái để nút Gửi/Dừng không bị kẹt
          const wasLive = Object.keys(runsRef.current).filter((id) => isLive(runsRef.current[id]));
          runsRef.current = syncRuns(runsRef.current, evt.state.runs);
          setRuns(runsRef.current);
          settleMessages(wasLive.filter((id) => !isLive(runsRef.current[id])));
        } else if (evt.type === 'error' && evt.busy) {
          // Bị từ chối vì đang có tác vụ khác chạy: chỉ báo, không đổi trạng thái của tác vụ đang chạy
          showToast(evt.message || 'Agent đang chạy một tác vụ khác.');
        } else if (evt.type === 'error') {
          if (before.mode === 'agent') sound.stopMusic();
          sound.sfx('confused_tilt');
          settleMessages([runSid]);
          // Tin chưa được trả lời thì trả lại ô nhập để không phải gõ lại.
          if (evt.problem && here) setPrompt((cur) => cur || lastSentRef.current[runSid] || '');
          if (!isLumiRef.current || !evt.problem || !here) showToast(evt.message || 'Đã xảy ra lỗi.');
        }
      },
      (connected) => setWsConnected(connected)
    );
    socketRef.current = sock;
    return () => sock.close();
  }, []);

  useEffect(() => {
    const unsubscribe = window.glassElectron?.onGlobalKillSwitch?.(() => {
      runsRef.current = Object.fromEntries(Object.entries(runsRef.current).map(([id, x]) => [id, isLive(x) ? { ...finished(x), broken: true } : x]));
      setRuns(runsRef.current);
      showToast('Đã kích hoạt dừng khẩn cấp (Ctrl+Alt+K).');
    });
    return () => {
      if (typeof unsubscribe === 'function') unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (!isRunning || !phaseStartTs) {
      setPhaseElapsedSec(0);
      return;
    }
    const id = setInterval(() => {
      setPhaseElapsedSec((Date.now() - phaseStartTs) / 1000);
    }, 100);
    return () => clearInterval(id);
  }, [isRunning, phaseStartTs]);

  const lastMsgLen = messages.length ? (messages[messages.length - 1]?.content?.length || 0) : 0;
  useEffect(() => {
    feedEndRef.current?.scrollIntoView({ behavior: 'auto' });
  }, [messages.length, lastMsgLen, pendingApproval, quotaInfo]);

  function togglePillMode(enabled) {
    if (pillAnimTimerRef.current) {
      clearTimeout(pillAnimTimerRef.current);
      pillAnimTimerRef.current = null;
    }
    if (enabled) {
      if (pillModeRef.current) return;
      pillModeRef.current = true;
      setPillTransition('to-pill');
      pillAnimTimerRef.current = setTimeout(() => {
        pillAnimTimerRef.current = null;
        window.glassElectron?.setPillMode?.(true, 494);
        setPillMode(true);
        setPillTransition('');
      }, 600);
    } else {
      if (!pillModeRef.current) return;
      pillModeRef.current = false;
      setPillTransition('from-pill');
      pillAnimTimerRef.current = setTimeout(() => {
        pillAnimTimerRef.current = null;
        window.glassElectron?.setPillMode?.(false, 494);
        setPillMode(false);
        setPillTransition('stage-enter');
        pillAnimTimerRef.current = setTimeout(() => {
          pillAnimTimerRef.current = null;
          setPillTransition('');
        }, 700);
      }, 180);
    }
  }

  async function handleNewChat() {
    cue('wake_tap');
    openSession(null);
    setHeadlineIdx((prev) => pickRandomHeadlineIdx(prev));
    setPrompt('');
    setAttachedFile(null);
    setSelectedFolder(null);
  }

  useEffect(() => {
    if (!atMention.open) return undefined;
    let cancelled = false;
    setAtLoading(true);
    const t = setTimeout(async () => {
      try {
        const res = await api.quickPickFiles(atMention.query, selectedFolder?.path || '');
        if (!cancelled) {
          setAtItems(res?.items || []);
          setAtIndex(0);
        }
      } catch (_) {
        if (!cancelled) setAtItems([]);
      } finally {
        if (!cancelled) setAtLoading(false);
      }
    }, 110);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [atMention.open, atMention.query, selectedFolder?.path]);

  function handlePromptChange(val, caretPos) {
    setPrompt(val);
    const pos = typeof caretPos === 'number' ? caretPos : val.length;
    const before = val.slice(0, pos);
    const m = before.match(/(?:^|\s)@([^\s@]*)$/);
    if (m) {
      const tokenLen = m[1].length + 1;
      setAtMention({
        open: true,
        query: m[1],
        startIdx: pos - tokenLen,
        endIdx: pos,
      });
    } else if (atMention.open) {
      setAtMention({ open: false, query: '', startIdx: -1, endIdx: -1 });
    }
  }

  async function handleSelectAtItem(item) {
    if (!item) return;
    const before = atMention.startIdx >= 0 ? prompt.slice(0, atMention.startIdx) : prompt;
    const after = atMention.endIdx >= 0 ? prompt.slice(atMention.endIdx) : '';
    setAtMention({ open: false, query: '', startIdx: -1, endIdx: -1 });

    if (item.is_dir) {
      setPrompt((before + after).replace(/^\s+/, ''));
      try {
        const info = await api.scanFolder(item.path);
        if (info?.ok) {
          setSelectedFolder(info);
          showToast(`Đã gắn nhanh thư mục "${info.name}" (${info.supported_count}/${info.file_count} tệp).`);
        } else {
          showToast(info?.error || 'Không đọc được thư mục.');
        }
      } catch (err) {
        showToast(`Lỗi quét thư mục: ${err.message}`);
      }
    } else {
      const insertText = `${item.path} `;
      setPrompt(before + insertText + after);
      showToast(`Đã gắn đường dẫn "${item.name}".`);
    }
  }

  async function handleTogglePinSession(sessionId, pinned) {
    try {
      const res = await api.updateSession(sessionId, { pinned });
      if (res?.sessions) takeSessions(res.sessions);
      showToast(pinned ? 'Đã ghim cuộc trò chuyện lên đầu.' : 'Đã bỏ ghim cuộc trò chuyện.');
    } catch (err) {
      showToast(`Không thể cập nhật ghim: ${err.message}`);
    }
  }

  async function handleRenameSession(sessionId, title) {
    try {
      const res = await api.updateSession(sessionId, { title });
      if (res?.sessions) takeSessions(res.sessions);
      showToast('Đã đổi tên cuộc trò chuyện.');
    } catch (err) {
      showToast(`Không thể đổi tên: ${err.message}`);
    }
  }

  async function openLog(sid = activeSessionId) {
    setLog({ sid, entries: null });
    try {
      const { entries } = await api.getRunLog(sid);
      setLog((cur) => (cur?.sid === sid ? { sid, entries } : cur));
    } catch (err) {
      setLog(null);
      showToast(err.message);
    }
  }

  function exportLog() {
    const url = URL.createObjectURL(new Blob([JSON.stringify({ title: titleOf(log.sid), entries: log.entries }, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `nhat-ky-agent-${log.sid}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function copyLogSummary(text) {
    try {
      await navigator.clipboard.writeText(text);
      showToast('Đã sao chép tóm tắt nhật ký.');
    } catch (_) {
      showToast('Chưa sao chép được, bạn thử lại nhé.');
    }
  }

  async function handlePauseAgent() {
    try {
      await api.pauseAgent(runId);
      patchLive(runId, { status: 'paused_user' });
      cue('pause');
      showToast('Đã tạm dừng Agent — bấm Tiếp tục khi bạn sẵn sàng.');
    } catch (err) {
      showToast(`Không thể tạm dừng: ${err.message}`);
    }
  }

  async function handleResumeUserAgent() {
    try {
      await api.resumeRun(runId);
      patchLive(runId, { status: 'running' });
      flashLumi('resume', 850);
      cue('resume');
      showToast('Đã tiếp tục chạy Agent.');
    } catch (err) {
      showToast(`Không thể tiếp tục: ${err.message}`);
    }
  }

  /** Xóa không hỏi lại: phiên ẩn ngay và còn 5 giây để hoàn tác, hết giờ mới xóa thật. */
  function handleDeleteSession(e, sessionId) {
    e.stopPropagation();
    if (isLive(runsRef.current[sessionId])) {
      showToast('Phiên này đang chạy. Hãy dừng trước khi xóa.');
      return;
    }
    if (trash) dropSession(trash);
    if (activeSessionId === sessionId) openSession(null);
    const item = { id: sessionId, title: titleOf(sessionId) };
    item.timer = setTimeout(() => dropSession(item), 5000);
    setTrash(item);
  }

  async function dropSession(item) {
    clearTimeout(item.timer);
    try {
      const res = await api.deleteSession(item.id);
      takeSessions(res.sessions);
    } catch (err) {
      showToast(err.message);
    }
    setTrash((cur) => (cur?.id === item.id ? null : cur));
  }

  function undoDelete() {
    clearTimeout(trash.timer);
    setTrash(null);
    openSession(trash.id);
  }

  async function handleCycleTime() {
    const nextIdx = (timePresetIdx + 1) % (isLumi ? TIME_PRESETS.length : TIME_PRESETS.length - 1);
    setTimePresetIdx(nextIdx);
    const sec = TIME_PRESETS[nextIdx].sec;
    if (config) {
      try {
        const res = await api.updateSettings({ default_time_limit_sec: sec });
        setConfig(res.config);
      } catch (_) {}
    }
  }

  async function handleToggleAutonomy() {
    if (!config) return;
    const nextMode = config.settings.autonomy_mode === 'full_auto' ? 'approve_each' : 'full_auto';
    try {
      const res = await api.updateSettings({ autonomy_mode: nextMode });
      setConfig(res.config);
      cue(nextMode === 'approve_each' ? 'shield_pulse' : 'blink');
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handleRunPlaybook(pb) {
    if (pb.platform === 'android') {
      showToast('Kĩ Năng điện thoại chỉ chạy trên điện thoại.');
      return;
    }
    if (desktopRunId(runs)) {
      showToast('Agent đang điều khiển máy tính cho một việc khác.');
      return;
    }
    if (!wsConnected) {
      showToast('Đang kết nối backend Python (127.0.0.1:8765)...');
      return;
    }
    const baseCmd = (pb.prompt_template || pb.title || '').trim();
    const stepsTxt = (pb.steps || []).map((s, i) => `${i + 1}. ${s}`).join('\n');
    // Quy trình có sẵn: backend tự lấy các bước theo tên nên chỉ gửi câu lệnh ngắn.
    const fullPrompt = pb.run_prompt ? pb.run_prompt : stepsTxt
      ? `${baseCmd}\n\n[Thực hiện theo quy trình "${pb.title}"]:\n${stepsTxt}`
      : baseCmd;

    try {
      const created = await api.createSession(pb.title.slice(0, 48));
      const sid = created.session.id;
      setSessions((prev) => [created.session, ...prev]);
      openSession(sid);
      appendMessageToSession(sid, { role: 'user', content: fullPrompt, ts: Date.now() });

      const timeLimitSec = TIME_PRESETS[timePresetIdx].sec;
      const autonomyMode = config?.settings?.autonomy_mode || 'approve_each';
      socketRef.current?.send({
        type: 'start_run',
        session_id: sid,
        prompt: fullPrompt,
        time_limit_sec: timeLimitSec,
        autonomy_mode: autonomyMode,
      });
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handlePickFolder() {
    try {
      const picked = await window.glassElectron?.pickFolder?.();
      if (!picked) return;
      const info = await api.scanFolder(picked);
      if (info?.ok) {
        setSelectedFolder(info);
        showToast(`Đã gắn thư mục "${info.name}" (${info.supported_count}/${info.file_count} tệp đọc được).`);
      } else {
        showToast(info?.error || 'Không đọc được thư mục.');
      }
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handleQuickExport(msg, fmt) {
    try {
      const res = await api.exportFolderResult({
        folder_path: msg.folder_path || selectedFolder?.path || null,
        filename: `Tong_hop_${Date.now().toString().slice(-5)}`,
        format: fmt,
        content: msg.content || '',
        title: `Báo cáo tổng hợp (${selectedFolder?.name || 'GlassAgent'})`,
      });
      if (res?.ok) {
        showToast(`Đã lưu: ${res.name}`);
        window.glassElectron?.openPath?.(res.path);
      }
    } catch (err) {
      showToast(err.message);
    }
  }

  function handleAddRefImages(fileList) {
    const files = Array.from(fileList || []).filter((f) => f && f.type && f.type.startsWith('image/'));
    if (files.length === 0) return;
    files.slice(0, 4).forEach((file) => {
      const reader = new FileReader();
      reader.onload = () => {
        const dataUrl = String(reader.result || '');
        const comma = dataUrl.indexOf(',');
        const b64 = comma >= 0 ? dataUrl.slice(comma + 1) : '';
        if (!b64) return;
        setRefImages((prev) => {
          if (prev.length >= 4) return prev;
          return [
            ...prev,
            {
              id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
              name: file.name || 'reference.png',
              mime_type: file.type || 'image/png',
              base64: b64,
              dataUrl,
            },
          ];
        });
      };
      reader.readAsDataURL(file);
    });
  }

  async function handleReuseGeneratedImage(genImg) {
    const rawDataUrl = genImg?.data_url || (genImg?.src && genImg.src.startsWith('data:') ? genImg.src : '');
    const fileName = genImg?.file_name || genImg?.filename || 'generated.png';
    if (rawDataUrl) {
      const comma = rawDataUrl.indexOf(',');
      const b64 = comma >= 0 ? rawDataUrl.slice(comma + 1) : '';
      if (!b64) return;
      setChatMode('image_gen');
      setRefImages((prev) => [
        ...prev.slice(0, 3),
        {
          id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
          name: fileName,
          mime_type: genImg.mime_type || 'image/png',
          base64: b64,
          dataUrl: rawDataUrl,
        },
      ]);
      showToast('Đã thêm ảnh vào danh sách ảnh tham chiếu.');
      return;
    }
    if (genImg?.src) {
      try {
        const resp = await fetch(genImg.src);
        const blob = await resp.blob();
        const dataUrl = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result || ''));
          reader.onerror = reject;
          reader.readAsDataURL(blob);
        });
        const comma = dataUrl.indexOf(',');
        const b64 = comma >= 0 ? dataUrl.slice(comma + 1) : '';
        if (!b64) return;
        setChatMode('image_gen');
        setRefImages((prev) => [
          ...prev.slice(0, 3),
          {
            id: `${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
            name: fileName,
            mime_type: blob.type || genImg.mime_type || 'image/png',
            base64: b64,
            dataUrl,
          },
        ]);
        showToast('Đã thêm ảnh từ Thư viện vào ảnh tham chiếu.');
      } catch (_) {
        showToast('Không thể nạp ảnh làm ảnh mẫu.');
      }
    }
  }

  async function handleDownloadGeneratedImage(genImg) {
    const fileName = genImg?.file_name || genImg?.filename || `glass-image-${Date.now()}.png`;
    if (genImg?.data_url) {
      const a = document.createElement('a');
      a.href = genImg.data_url;
      a.download = fileName;
      a.click();
      return;
    }
    if (genImg?.src) {
      try {
        const resp = await fetch(genImg.src);
        const blob = await resp.blob();
        const objUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = objUrl;
        a.download = fileName;
        a.click();
        setTimeout(() => URL.revokeObjectURL(objUrl), 1500);
      } catch (_) {
        showToast('Không tải được ảnh.');
      }
    }
  }

  async function handleDeleteGalleryImage(filename) {
    try {
      await api.deleteGalleryImage(filename);
      setGalleryImages((prev) => prev.filter((x) => x.filename !== filename));
      if (lightboxItem?.filename === filename) {
        setLightboxItem(null);
      }
      showToast('Đã xóa ảnh khỏi thư viện.');
    } catch (err) {
      showToast(err.message || 'Không xóa được ảnh.');
    }
  }

  function openImageLightbox(item, list = null) {
    if (!item) return;
    const normalized = {
      ...item,
      src: item.src || item.data_url || item.dataUrl || '',
      filename: item.filename || item.file_name || item.name || 'Ảnh AI',
    };
    if (!normalized.src) return;
    setLightboxItem(normalized);
    setLightboxItems(Array.isArray(list) && list.length > 0 ? list : [normalized]);
  }

  function handleCardDragEnter(e) {
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current += 1;
    if (e.dataTransfer?.types && Array.from(e.dataTransfer.types).includes('Files')) {
      setDragOverCard(true);
    }
  }

  function handleCardDragOver(e) {
    e.preventDefault();
    e.stopPropagation();
    if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
  }

  function handleCardDragLeave(e) {
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) setDragOverCard(false);
  }

  function handleCardDrop(e) {
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current = 0;
    setDragOverCard(false);
    const files = Array.from(e.dataTransfer?.files || []);
    if (files.length === 0) return;
    const imgFiles = files.filter((f) => f.type && f.type.startsWith('image/'));
    if (imgFiles.length > 0) {
      if (chatMode === 'image_gen' || imgFiles.length > 1) {
        if (chatMode !== 'image_gen') setChatMode('image_gen');
        handleAddRefImages(imgFiles);
        showToast(`Đã thả ${Math.min(imgFiles.length, 4)} ảnh tham chiếu.`);
        return;
      }
      // Single image dropped in chat/agent: attach for Vision or ref if image_gen
      const f = imgFiles[0];
      const realPath = window.glassElectron?.getPathForFile?.(f) || f.path || '';
      if (realPath) {
        setAttachedFile({ name: f.name, path: realPath });
        cue('file_drop');
        showToast(`Đã đính kèm ảnh: ${f.name}`);
      } else {
        setChatMode('image_gen');
        handleAddRefImages(imgFiles);
        showToast(`Đã thêm ảnh tham chiếu: ${f.name}`);
      }
      return;
    }
    const f = files[0];
    const realPath = window.glassElectron?.getPathForFile?.(f) || f.path || '';
    setAttachedFile({ name: f.name, path: realPath });
    cue('file_drop');
    showToast(`Đã đính kèm tệp: ${f.name}`);
  }

  function handleCycleAspect() {
    const ratios = ['1:1', '16:9', '9:16', '4:3', '3:4'];
    const idx = ratios.indexOf(imageAspect);
    setImageAspect(ratios[(idx + 1) % ratios.length]);
  }

  async function handleSend() {
    if (isRunning) {
      await handleStop();
      return;
    }
    const trimmedCmd = prompt.trim().toLowerCase();
    if (trimmedCmd === '/compact' || trimmedCmd.startsWith('/compact ')) {
      setPrompt('');
      if (!activeSessionId) {
        showToast('Chưa có cuộc trò chuyện nào đang mở để nén.');
        return;
      }
      showToast('Đang nén ngữ cảnh cuộc trò chuyện...');
      try {
        const res = await api.compactSession(activeSessionId);
        if (res?.sessions) takeSessions(res.sessions);
        const r = res?.result || {};
        if (r.compacted) {
          showToast(`Đã nén từ ${r.before_count} xuống còn ${r.after_count} tin nhắn.`);
        } else {
          showToast(r.reason || 'Cuộc trò chuyện còn ngắn, chưa cần nén.');
        }
      } catch (err) {
        showToast(`Lỗi nén ngữ cảnh: ${err.message}`);
      }
      return;
    }
    const text =
      prompt.trim() ||
      (attachedFile
        ? 'Hãy phân tích chi tiết tệp đính kèm này.'
        : selectedFolder
          ? `Hãy tổng hợp nội dung chính của các tài liệu trong thư mục ${selectedFolder.name}.`
          : '');
    if (!text) return;
    if (!wsConnected) {
      showToast('Đang kết nối backend Python (127.0.0.1:8765)...');
      return;
    }

    const fullPrompt = attachedFile
      ? `${text}\n\n[Tệp đính kèm: ${attachedFile.name}${attachedFile.path ? ` | ${attachedFile.path}` : ''}]`
      : text;

    if (chatMode === 'agent' && desktopRunId(runs)) {
      showToast('Agent đang điều khiển máy tính cho một việc khác. Bạn vẫn dùng được Chat, Tạo ảnh và Code Web trong lúc chờ.');
      return;
    }

    let sid = activeSessionId;
    if (!sid) {
      try {
        const created = await api.createSession(text.slice(0, 48));
        sid = created.session.id;
        setSessions((prev) => [created.session, ...prev]);
        openSession(sid);
      } catch (err) {
        showToast(err.message);
        return;
      }
    }

    lastSentRef.current[sid] = text;
    patchRun(sid, { problem: null });
    const sentRefs = chatMode === 'image_gen' ? refImages : [];
    appendMessageToSession(sid, {
      role: 'user',
      content: fullPrompt,
      refPreviews: sentRefs.map((r) => ({ name: r.name, dataUrl: r.dataUrl })),
      ts: Date.now(),
    });
    setPrompt('');
    setAttachedFile(null);
    if (chatMode === 'image_gen') setRefImages([]);

    const timeLimitSec = TIME_PRESETS[timePresetIdx].sec;
    const autonomyMode = config?.settings?.autonomy_mode || 'approve_each';

    const ok = socketRef.current?.send({
      type: 'start_run',
      session_id: sid,
      prompt: fullPrompt,
      time_limit_sec: timeLimitSec,
      autonomy_mode: autonomyMode,
      chat_mode: chatMode,
      chat_search: chatSearch,
      chat_thinking: chatThinking,
      attachment: attachedFile ? { name: attachedFile.name, path: attachedFile.path || '' } : null,
      folder_path: selectedFolder?.path || null,
      reference_images: sentRefs.map((r) => ({ name: r.name, mime_type: r.mime_type, base64: r.base64 })),
      aspect_ratio: imageAspect,
    });

    if (ok) cue('step', 1260, 0.11);
    if (!ok) {
      showToast('Không gửi được lệnh qua WebSocket.');
      return;
    }

    // Auto-minimize is triggered only by backend plan_created for browser tasks
  }

  async function handleStop() {
    if (activeRunMode === 'agent') sound.stopMusic();
    cue('reject_cancel');
    patchRun(runId, { ...finished(run), problem: null, broken: true });
    try {
      await api.stopAgent(runId);
    } catch (_) {}
  }

  async function handleApprovalDecision(decision) {
    try {
      await api.sendApproval(decision, runId);
      cue(decision === 'deny' ? 'reject_cancel' : 'approve_ok');
      patchLive(runId, { approval: null, status: 'running' });
      if (decision === 'allow_always') {
        const fresh = await api.getConfig();
        setConfig(fresh);
      }
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handleResumeQuota() {
    try {
      await api.resumeRun();
      patchLive(runId, { quota: null, status: 'running' });
      cue('resume');
      showToast('Đang tiếp tục phiên làm việc...');
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handleSwitchSource() {
    try {
      const res = await api.updateSettings({ auto_rotate_until_done: true });
      setConfig(res.config);
      await handleResumeQuota();
    } catch (err) {
      showToast(err.message);
    }
  }

  /** Dán key ngay trên thẻ báo lỗi: kiểm tra trước, key dùng được mới lưu. Trả về lời báo lỗi, hoặc '' khi xong. */
  async function handleProblemKey(provider, apiKey) {
    const check = await api.testConnection(provider, null, apiKey);
    if (!check?.ok) {
      if (check?.status_hint === 'busy') return 'Chưa kiểm tra được vì mạng hoặc máy chủ của hãng đang bận. Bạn thử lại sau ít giây.';
      return check?.status_hint === 'quota_exceeded'
        ? 'Key này đúng nhưng cũng đã hết lượt dùng.'
        : 'Key này chưa dùng được. Bạn kiểm tra lại xem đã chép đủ ký tự và chọn đúng hãng chưa.';
    }
    await api.addKey(provider, 'Key thêm khi báo lỗi', apiKey);
    // Phải bật tự đổi nguồn thì key vừa thêm mới được dùng tới.
    const res = await api.updateSettings({ auto_rotate_until_done: true });
    setConfig(res.config);
    if (problem?.paused) await handleResumeQuota();
    else {
      patchRun(runId, { problem: null });
      showToast('Key dùng được. Bạn bấm Gửi để thử lại.');
    }
    return '';
  }

  function handleComposerMove(e) {
    const rect = e.currentTarget.getBoundingClientRect();
    e.currentTarget.style.setProperty('--mx', `${e.clientX - rect.left}px`);
    e.currentTarget.style.setProperty('--my', `${e.clientY - rect.top}px`);
  }

  const activeRoleCfg =
    chatMode === 'chat'
      ? (chatThinking
          ? (config?.model_roles?.thinking || config?.model_roles?.chat)
          : chatSearch
            ? (config?.model_roles?.search || config?.model_roles?.chat)
            : (config?.model_roles?.chat || config?.model_roles?.coordinator))
      : chatMode === 'image_gen'
        ? config?.model_roles?.image_gen
      : (chatMode === 'web_builder' || chatMode === 'code_studio')
        ? (config?.model_roles?.coder || config?.model_roles?.coordinator)
        : (config?.model_roles?.coordinator || config?.model_roles?.vision);

  const activeModelName = (() => {
    const prov = activeRoleCfg?.provider || 'gemini';
    const mod = activeRoleCfg?.model || (chatMode === 'image_gen' ? 'flux' : 'gemini-2.5-flash');
    const noKeyFree = prov === 'pollinations' || prov === 'aihorde';
    const provKeys = config?.providers?.[prov]?.keys || [];
    const hasActiveKey = noKeyFree || provKeys.some((k) => k && k.enabled !== false && k.status !== 'quota_exceeded');
    if (hasActiveKey) return mod;
    const fallbacks = ['groq', 'openrouter', 'gemini', 'openai', 'anthropic', 'cerebras', 'mistral'];
    for (const fb of fallbacks) {
      const fbKeys = config?.providers?.[fb]?.keys || [];
      if (fbKeys.some((k) => k && k.enabled !== false && k.status !== 'quota_exceeded')) {
        const fbModel = (config?.providers?.[fb]?.cached_models || [])[0] || fb.toUpperCase();
        return `${fbModel} (dự phòng)`;
      }
    }
    return chatMode === 'image_gen' ? 'flux (miễn phí)' : mod;
  })();
  const isFullAuto = config?.settings?.autonomy_mode === 'full_auto';
  const isProMode = config?.settings?.app_mode === 'pro';
  // Giao diện Lumi có Code Web ngay ở chế độ Cơ bản; giao diện gốc giữ như cũ.
  const canBuildWeb = isProMode || (config?.settings?.theme_pack || 'lumi') === 'lumi';
  // Cài đặt nằm ở backend nên đến sau khung hình đầu; nhớ giao diện lần trước để không nháy sai màu.
  const [lastLook] = useState(() => {
    try { return JSON.parse(localStorage.getItem('glass.lastLook')) || {}; } catch { return {}; }
  });
  const lookSettings = config?.settings || lastLook;
  const themePack = lookSettings.theme_pack || 'lumi';
  const isLumi = themePack === 'lumi';
  settingsRef.current = config?.settings;
  isLumiRef.current = isLumi;
  const slot = useSlot();
  const lumi = lumiSettings(lookSettings, { slot, mode: chatMode });
  setLumiEyes(lumi.eyes);
  // Giao diện Lumi có hình nền riêng nên cửa sổ luôn đặc, không dùng chất liệu kính của bản cũ.
  const glassMaterial = isLumi ? 'video' : effectiveMaterial(config?.settings?.glass_material);
  // below ~70% the whole window (text included) fades into the desktop behind it
  const glassOpacity = Math.max(70, Math.min(100, Number(config?.settings?.glass_opacity ?? 100) || 100));
  const glassBlur = config?.settings?.glass_blur ?? 14;
  const glassPrismaticRim = config?.settings?.glass_prismatic_rim !== false;
  const glassAlwaysOnTop = Boolean(config?.settings?.glass_always_on_top);
  const glassSound = config?.settings?.glass_sound !== false;
  const soundReady = Boolean(config);
  const soundOpts = JSON.stringify(soundOptions(config?.settings, isLumi));

  useEffect(() => {
    if (soundReady) sound.configure(JSON.parse(soundOpts));
  }, [soundReady, soundOpts]);

  useEffect(() => {
    if (!soundReady || !isLumi) return;
    const first = nextIntro(config.settings?.intro_on_open !== false);
    if (first) setIntro(first);
    else {
      sound.sfx('boot');
      setTouring(!config.settings?.tour_done);
    }
    // Chỉ xét một lần khi mở app, đổi giao diện hay cài đặt sau đó không chiếu lại.
  }, [soundReady]);

  // Có việc chạy (ví dụ điện thoại ra lệnh) thì nhường chỗ ngay để thấy tiến độ và yêu cầu duyệt.
  const anyRunning = Object.values(runs).some(isLive);
  useEffect(() => {
    if (!anyRunning) return;
    setIntro(null);
    setTouring(false);
  }, [anyRunning]);

  function closeIntro() {
    setIntro(null);
    if (!config?.settings?.tour_done) setTouring(true);
  }

  async function closeTour() {
    setTouring(false);
    flashLumi('smile', 2000);
    if (config?.settings?.tour_done) return;
    try {
      const res = await api.updateSettings({ tour_done: true });
      if (res?.config) setConfig(res.config);
    } catch (_) {}
  }

  // Câu hỏi phải nghĩ lâu thì đệm một đoạn nhạc ngắn, đúng một lần.
  const thinkingLong = agentStatus === 'running' && activeRunMode !== 'agent';
  useEffect(() => {
    if (!thinkingLong) return undefined;
    const hum = setTimeout(() => sound.sfx('thinking_loop'), 2500);
    const t = setTimeout(() => sound.track('focus'), 6000);
    return () => { clearTimeout(hum); clearTimeout(t); };
  }, [thinkingLong]);

  // Việc chạy lâu: sau đoạn nhạc mở màn, một tiếng ngân nhẹ báo Lumi vẫn đang làm. Cũng chỉ một lần.
  const cruising = agentStatus === 'running' && activeRunMode === 'agent';
  useEffect(() => {
    if (!cruising) return undefined;
    const t = setTimeout(() => sound.sfx('agent_cruise'), 50000);
    return () => clearTimeout(t);
  }, [cruising, runId]);

  // Tầng Đỏ mà mãi chưa ai xử lý thì nhắc thêm đúng một lần, êm hơn tiếng khóa đầu tiên.
  const redHeld = run.guard?.kind === 'red';
  useEffect(() => {
    if (!redHeld) return undefined;
    const t = setTimeout(() => sound.sfx('red_siren_calm'), 8000);
    return () => clearTimeout(t);
  }, [redHeld, runId]);

  useEffect(() => window.glassElectron?.onOpenSession?.((id) => {
    openSession(id);
    togglePillMode(false);
  }), []);

  useEffect(() => {
    window.glassElectron?.setWindowOpacity?.(glassOpacity / 100);
  }, [glassOpacity]);

  const splashName = String(config?.settings?.user_name || '').trim();
  useEffect(() => {
    // Màn chào hiện trước khi giao diện chạy nên màu và tên phải nhớ từ lần trước.
    if (!config) return;
    const kept = Object.entries(config.settings || {}).filter(([k]) => k === 'theme_pack' || k.startsWith('lumi_'));
    try { localStorage.setItem('glass.lastLook', JSON.stringify(Object.fromEntries(kept))); } catch { /* không lưu được thì chỉ nháy màu */ }
    window.glassElectron?.rememberSplash?.({ lumi: isLumi, look: lumi.look, name: splashName });
  }, [Boolean(config), isLumi, lumi.look, lumi.wallpaper, splashName]);

  useEffect(() => {
    window.glassElectron?.setAlwaysOnTop?.(glassAlwaysOnTop);
  }, [glassAlwaysOnTop]);

  useEffect(() => {
    window.glassElectron?.setGlassMaterial?.(glassMaterial);
  }, [glassMaterial]);

  useEffect(() => {
    document.documentElement.style.setProperty('--glass-blur', `${glassBlur}px`);
  }, [glassBlur]);

  useEffect(() => {
    setThemeSwitching(true);
    const t = setTimeout(() => setThemeSwitching(false), 420);
    return () => clearTimeout(t);
  }, [themePack, glassMaterial]);

  useEffect(() => {
    const vid = classicVidRef.current;
    if (!vid) return;
    function syncClassic() {
      const active = themePack === 'classic' && glassMaterial === 'video' && !document.hidden;
      if (active) {
        const pr = vid.play();
        if (pr && typeof pr.catch === 'function') pr.catch(() => {});
      } else {
        try {
          vid.pause();
        } catch (_) {}
      }
    }
    syncClassic();
    document.addEventListener('visibilitychange', syncClassic);
    return () => document.removeEventListener('visibilitychange', syncClassic);
  }, [themePack, glassMaterial, themeMediaUrls.classic]);

  useEffect(() => {
    const unsub = window.glassElectron?.onOpenGlassLens?.(() => {
      cue('glass_slide', 1460, 0.12);
      setLensOpen(true);
    });
    return () => {
      if (typeof unsub === 'function') unsub();
    };
  }, [glassSound, isLumi]);

  async function handleTogglePinTop() {
    if (!config) return;
    const next = !glassAlwaysOnTop;
    try {
      const res = await api.updateSettings({ glass_always_on_top: next });
      setConfig(res.config);
      cue(next ? 'gaze_lock' : 'blink', next ? 1380 : 980, 0.1);
      showToast(next ? 'Đã ghim GlassAgent luôn nổi trên cùng.' : 'Đã tắt ghim nổi.');
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handleCaptureBehindAndSend(customPrompt = null) {
    if (capturingScreen || isRunning) return;
    setCapturingScreen(true);
    setLensOpen(false);
    try {
      await window.glassElectron?.hideForCapture?.(true, glassOpacity / 100);
      const cap = await api.captureScreen();
      await window.glassElectron?.hideForCapture?.(false, glassOpacity / 100);
      if (!cap?.ok || !cap?.path) {
        showToast(cap?.error || 'Không chụp được màn hình phía sau.');
        return;
      }
      cue('file_drop', 1520, 0.14);
      const fileObj = { name: cap.name, path: cap.path };
      const q = (customPrompt || lensPrompt || '').trim() || 'Hãy nhìn ảnh màn hình phía sau này, tóm tắt nội dung chính và hỗ trợ mình xử lý.';
      setLensPrompt('');
      if (!wsConnected) {
        setAttachedFile(fileObj);
        setPrompt(q);
        showToast('Đã chụp màn hình phía sau — chờ kết nối backend để gửi.');
        return;
      }
      let sid = activeSessionId;
      if (!sid) {
        const created = await api.createSession(q.slice(0, 48));
        sid = created.session.id;
        setSessions((prev) => [created.session, ...prev]);
        openSession(sid);
      }
      const fullPrompt = `${q}

[Glass Lens — Màn hình phía sau: ${fileObj.name}]`;
      appendMessageToSession(sid, { role: 'user', content: fullPrompt, ts: Date.now() });
      socketRef.current?.send({
        type: 'start_run',
        session_id: sid,
        prompt: fullPrompt,
        time_limit_sec: TIME_PRESETS[timePresetIdx].sec,
        autonomy_mode: config?.settings?.autonomy_mode || 'approve_each',
        chat_mode: 'chat',
        chat_search: chatSearch,
        chat_thinking: chatThinking,
        attachment: fileObj,
        folder_path: selectedFolder?.path || null,
      });
    } catch (err) {
      await window.glassElectron?.hideForCapture?.(false, glassOpacity / 100);
      showToast(err.message);
    } finally {
      setCapturingScreen(false);
    }
  }

  useEffect(() => {
    setHeadlineIdx((prev) => pickRandomHeadlineIdx(prev));
  }, [chatMode, activeSessionId]);

  useEffect(() => {
    if ((!isProMode && chatMode === 'code_studio') || (!canBuildWeb && chatMode === 'web_builder')) {
      setChatMode('chat');
      setActiveArtifact(null);
    }
  }, [isProMode, canBuildWeb, chatMode]);

  const timeLimited = TIME_PRESETS[timePresetIdx].sec > 0;
  const lumiMood = pendingApproval ? 'ask'
    : problem ? (problem.retrying ? 'think' : problem.kind === 'auth' ? 'red_lock' : 'ask')
    : run.guard ? (run.guard.kind === 'red' ? 'red_lock' : 'freeze')
    : voiceState ? 'voice'
    : agentStatus === 'paused_user' || agentStatus === 'paused_quota' ? 'pause'
      : lumiFlash || (isRunning && activeRunMode === 'agent' ? (run.remaining === null ? 'infinite' : 'agent_timer') : isRunning ? 'think' : null);
  useEffect(() => {
    window.glassElectron?.setTrayState?.({
      text: run.guard ? run.guard.title : pendingApproval ? 'Lumi đang xin duyệt' : agentStatus === 'paused_user' ? 'Lumi đang tạm dừng' : isRunning ? 'Lumi đang xử lý' : 'Lumi đang rảnh',
      running: isRunning,
      paused: agentStatus === 'paused_user',
      canPause: agentStatus === 'running' && activeRunMode === 'agent',
      mood: lumiMood,
      lan: phones.map((p) => `${p.device_name}${p.latency_ms ? ` · LAN ${p.latency_ms} ms` : ' · LAN'}`).join(', '),
      look: lumi.lightInk ? 'light' : 'dark',
      eyes: lumi.eyes,
    });
  }, [run.guard, pendingApproval, agentStatus, isRunning, activeRunMode, lumiMood, phones, lumi.lightInk, lumi.eyes]);
  const leavePill = () => { openSession(runId); togglePillMode(false); };

  if (pillMode && isLumi) {
    return (
      <LumiMiniBar
        run={run}
        look={lumi.look}
        light={lumi.lightInk}
        mood={lumiMood}
        canPause={activeRunMode === 'agent'}
        exiting={pillTransition === 'from-pill'}
        onDecision={handleApprovalDecision}
        onResumeQuota={handleResumeQuota}
        onPause={handlePauseAgent}
        onResume={handleResumeUserAgent}
        onStop={handleStop}
        onExpand={leavePill}
      />
    );
  }

  if (pillMode) {
    return (
      <FloatingMiniBar
        agentStatus={agentStatus}
        statusText={statusText}
        remainingSec={run.remaining}
        steps={run.steps}
        pendingApproval={pendingApproval}
        quotaInfo={quotaInfo}
        defaultDark={false}
        onDecision={handleApprovalDecision}
        onResumeQuota={handleResumeQuota}
        canPause={activeRunMode === 'agent'}
        onPause={handlePauseAgent}
        onResume={handleResumeUserAgent}
        onStop={handleStop}
        exiting={pillTransition === 'from-pill'}
        onExpand={leavePill}
      />
    );
  }

  function handleCycleChatMode() {
    const order = ['chat', 'image_gen', 'agent', ...(canBuildWeb ? ['web_builder'] : []), ...(isProMode ? ['code_studio'] : [])];
    const idx = order.indexOf(chatMode);
    setChatMode(order[(idx + 1) % order.length]);
  }

  function openSettingsTab(tab) {
    setSettingsTab(tab);
    setSettingsOpen(true);
    cue('glass_slide');
  }

  /** Tiếng tạm biệt dài gần nửa giây nên cửa sổ đợi một nhịp rồi mới đóng. */
  function closeApp() {
    if (!isLumi || !glassSound) { window.glassElectron?.close?.(); return; }
    sound.stopMusic();
    cue('app_close');
    setTimeout(() => window.glassElectron?.close?.(), 380);
  }

  function handleMinimizeToPill() {
    cue('sleep_fade', 1320, 0.10);
    togglePillMode(true);
  }

  function handleOpenLens() {
    cue('glass_slide', 1460, 0.11);
    setLensOpen(true);
  }

  function handleToggleGallery() {
    const next = !galleryOpen;
    setGalleryOpen(next);
    if (next) {
      cue('glass_slide');
      refreshGallery();
    }
  }

  const agentRunning = isRunning && activeRunMode === 'agent';
  const showProblem = isLumi && problem && !pendingApproval;
  const lumiModes = [
    { id: 'chat', label: 'Chat', hint: 'Trò chuyện, tìm kiếm, đọc tệp', icon: MessageCircle },
    { id: 'image_gen', label: 'Tạo ảnh', hint: 'Vẽ ảnh từ mô tả', icon: ImageIcon },
    { id: 'agent', label: 'Agent', hint: 'Tự thao tác trên máy tính', icon: Bot },
    { id: 'web_builder', label: 'Code Web', hint: 'Dựng trang và xem thử ngay', icon: Layout },
    ...(isProMode ? [
      { id: 'code_studio', label: 'Viết Code', hint: 'Viết và chạy mã', icon: Code2 },
    ] : []),
  ];
  const keyRolesOn = Boolean(config?.settings?.key_roles_enabled);
  const canvasMode = chatMode === 'web_builder' || chatMode === 'code_studio'; // hiệu ứng ở trên đã chặn chế độ chưa được mở
  const lumiPlusGroups = isLumi ? [
    chatMode === 'chat' ? [
      { label: 'Tìm kiếm', icon: Globe, toggle: true, active: chatSearch, onClick: () => setChatSearch((v) => !v), title: 'Tìm kiếm sâu thông tin mới nhất trên web' },
      { label: 'Suy nghĩ', icon: Brain, toggle: true, active: chatThinking, onClick: () => { if (!chatThinking) cue('ambient_zen_bg'); setChatThinking(!chatThinking); }, title: 'Suy nghĩ chuyên sâu từng bước trước khi trả lời' },
    ] : chatMode === 'agent' ? [
      { label: 'Giới hạn thời gian', icon: Clock, stay: true, value: TIME_PRESETS[timePresetIdx].label, onClick: handleCycleTime, title: 'Đổi giới hạn thời gian' },
      { label: 'Cách duyệt', icon: Shield, stay: true, value: isFullAuto ? 'Tự động' : 'Xin duyệt', onClick: handleToggleAutonomy, title: 'Chuyển chế độ Tự động / Xin duyệt' },
    ] : chatMode === 'image_gen' ? [
      { label: 'Ảnh mẫu', icon: ImageIcon, value: refImages.length ? `${refImages.length}/4` : '', onClick: () => refInputRef.current?.click(), title: 'Tải ảnh tham chiếu (tối đa 4 ảnh, hỗ trợ dán Ctrl+V)' },
      { label: 'Tỉ lệ khung hình', icon: Sparkles, stay: true, value: imageAspect, onClick: handleCycleAspect, title: 'Đổi tỉ lệ khung hình ảnh tạo' },
      { label: 'Thư viện ảnh', icon: Images, value: galleryImages.length || '', onClick: handleToggleGallery, title: 'Mở thư viện ảnh đã tạo (generated_images)' },
    ] : canvasMode ? [
      { label: activeArtifact ? 'Ẩn Canvas' : 'Mở Canvas', icon: Code2, onClick: handleToggleCanvas, title: 'Mở / Đóng khung xem trước và chạy mã Canvas' },
    ] : [],
    [
      { label: 'Đính kèm tệp', icon: Paperclip, onClick: () => fileInputRef.current?.click(), title: 'Đính kèm tệp' },
      { label: 'Chọn thư mục', icon: FolderOpen, value: selectedFolder?.name || '', onClick: handlePickFolder, title: 'Chọn thư mục tài liệu (Local Folder Agent)' },
      { label: 'Hỏi về màn hình phía sau', icon: ScanEye, onClick: handleOpenLens, title: 'Glass Lens — Nhìn màn hình phía sau (Ctrl+Shift+G)' },
    ],
    [
      { label: 'Model', icon: Sparkles, value: activeModelName, onClick: () => openSettingsTab('roles'), title: 'Chọn model cho từng việc' },
      { label: 'Key API', icon: KeyRound, active: keyRolesOn, value: keyRolesOn ? 'Đang bật' : 'Đang tắt', testId: 'key-mode-chip', onClick: () => openSettingsTab('keyroles'), title: 'Chế độ Key API: 1 key Điều phối, các key khác là Sub-Agent' },
      { label: 'Hạn mức', icon: Clock, onClick: () => openSettingsTab('usage'), title: 'Xem hạn mức đã dùng' },
    ],
    [
      { label: 'Ghim luôn nổi trên cùng', icon: Pin, toggle: true, active: glassAlwaysOnTop, onClick: handleTogglePinTop, title: 'Ghim cửa sổ nổi trên cùng' },
      { label: 'Thu gọn thành Mini-Bar', icon: Minimize2, onClick: handleMinimizeToPill, title: 'Thu gọn thành thanh Mini-Bar nổi' },
    ],
  ] : [];
  // Lựa chọn đang có hiệu lực hiện ngay trên ô nhập, vì nút + che chúng đi.
  const lumiActive = !isLumi ? [] : [
    chatMode === 'chat' && chatSearch && { label: 'Tìm kiếm', icon: Globe, title: 'Đang bật Tìm kiếm, bấm để tắt', onClick: () => setChatSearch(false) },
    chatMode === 'chat' && chatThinking && { label: 'Suy nghĩ', icon: Brain, title: 'Đang bật Suy nghĩ, bấm để tắt', onClick: () => setChatThinking(false) },
    chatMode === 'agent' && { label: TIME_PRESETS[timePresetIdx].label, icon: Clock, title: timeLimited ? 'Agent dừng sau thời gian này, bấm để đổi' : 'Agent chạy tới khi xong việc, bấm để đổi', onClick: handleCycleTime },
    chatMode === 'agent' && { label: isFullAuto ? 'Tự động' : 'Xin duyệt', warn: isFullAuto, icon: Shield, title: isFullAuto ? 'Agent tự làm, không hỏi. Bấm để đổi' : 'Agent hỏi trước mỗi bước. Bấm để đổi', onClick: handleToggleAutonomy },
    chatMode === 'image_gen' && { label: imageAspect, icon: Sparkles, title: 'Tỉ lệ ảnh, bấm để đổi', onClick: handleCycleAspect },
  ].filter(Boolean);

  function handleToggleCanvas() {
    if (activeArtifact) {
      setActiveArtifact(null);
      return;
    }
    setActiveArtifact({
      type: chatMode === 'web_builder' ? 'web' : 'code',
      language: chatMode === 'web_builder' ? 'html' : 'python',
      title: chatMode === 'web_builder' ? 'Web Preview' : 'Code Playground',
      code:
        chatMode === 'web_builder'
          ? '<!DOCTYPE html>\n<html lang="vi">\n<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>GlassAgent Studio</title><style>*{box-sizing:border-box;margin:0;padding:0}body{min-height:100vh;display:grid;place-items:center;font-family:-apple-system,BlinkMacSystemFont,Inter,sans-serif;background:radial-gradient(circle at 22% 18%,rgba(175,221,255,.22),transparent 42%),radial-gradient(circle at 80% 82%,rgba(244,157,112,.18),transparent 46%),#060911;color:#f8fafc;padding:24px}.glass{max-width:440px;padding:30px 28px;border-radius:24px;background:linear-gradient(155deg,rgba(255,255,255,.12),rgba(255,255,255,.03));backdrop-filter:blur(20px);border:1px solid rgba(255,255,255,.22);box-shadow:inset 0 1px 0 rgba(255,255,255,.45),0 24px 60px rgba(0,0,0,.45)}.badge{display:inline-block;font-size:11px;letter-spacing:.08em;text-transform:uppercase;padding:4px 10px;border-radius:999px;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.2);margin-bottom:14px}h1{font-size:24px;font-weight:600;letter-spacing:-.02em;margin-bottom:8px}p{font-size:14px;line-height:1.6;color:rgba(248,250,252,.72)}</style></head>\n<body><div class="glass"><span class="badge">Liquid Glass Canvas</span><h1>GlassAgent Studio</h1><p>Chỉnh sửa HTML/CSS/JS hoặc mô tả giao diện ở khung chat để xem trước trực tiếp.</p></div></body>\n</html>'
          : 'print("Xin chào từ GlassAgent Code Studio!")',
    });
  }

  const refImageInput = (
    <input
      ref={refInputRef}
      type="file"
      accept="image/*"
      multiple
      style={{ display: 'none' }}
      onChange={(e) => {
        handleAddRefImages(e.target.files);
        e.target.value = '';
      }}
    />
  );
  const attachInput = (
    <input
      ref={fileInputRef}
      type="file"
      style={{ display: 'none' }}
      onChange={(e) => {
        const f = e.target.files?.[0];
        if (f) {
          const realPath = window.glassElectron?.getPathForFile?.(f) || f.path || '';
          setAttachedFile({ name: f.name, path: realPath });
          cue('file_drop');
        }
        e.target.value = '';
      }}
    />
  );
  const sendButton = isLumi ? (
    <SendButton
      running={isRunning}
      onSend={handleSend}
      onState={(state) => {
        setVoiceState(state);
        if (state === 'listening') cue('voice');
        else if (state === 'writing') cue('voice_stop');
      }}
      onText={(text) => {
        setPrompt((p) => (p.trim() ? `${p.trimEnd()} ${text}` : text));
        composerRef.current?.focus();
      }}
      onError={showToast}
    />
  ) : (
    <button
      className={`send-btn ${isRunning ? 'stopping' : ''}`}
      onClick={handleSend}
      title={isRunning ? 'Dừng ngay' : 'Gửi lệnh'}
    >
      {isRunning ? <Square size={11} color="currentColor" fill="currentColor" /> : <ArrowUp size={14} color="currentColor" strokeWidth={2.2} />}
    </button>
  );

  return (
    <div className={`stage glass-mat-${isLumi ? 'lumi' : glassMaterial} ${isLumi ? `lumi-${lumi.look} ${lumi.lightInk ? 'lumi-ink-dark' : 'lumi-ink-light'} ${lumi.wallpaper.light ? 'lumi-wp-light' : 'lumi-wp-dark'}` : ''} theme-pack-${themePack} theme-mode-${chatMode} ${glassPrismaticRim ? 'prismatic-on' : ''} ${themeSwitching ? 'theme-switching' : ''} ${pillTransition === 'to-pill' ? 'stage-to-pill' : ''} ${pillTransition === 'stage-enter' ? 'stage-from-pill' : ''}`}>
      {isLumi ? (
        <LumiBackdrop wallpaper={lumi.wallpaper} mediaUrls={themeMediaUrls} fallbackVideo={BG_VIDEO_URL} />
      ) : themePack === 'studio_trio' ? (
        <ThemeBackdrop
          themePack={themePack}
          chatMode={chatMode}
          hasMessages={hasMessages}
          mediaUrls={themeMediaUrls}
        />
      ) : (
        <>
          {glassMaterial === 'video' && (
            <video
              ref={classicVidRef}
              className="stage-video"
              src={themeMediaUrls.classic || BG_VIDEO_URL}
              muted
              loop
              playsInline
              preload="metadata"
            />
          )}
          <WaterCanvas />
        </>
      )}

      <div className="frame">
        <ChatSidebar
          sidebarOpen={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
          onNewChat={handleNewChat}
          sessions={trash ? sessions.filter((s) => s.id !== trash.id) : sessions}
          activeSessionId={activeSessionId}
          onSelectSession={openSession}
          runs={runs}
          lumi={isLumi}
          onDeleteSession={handleDeleteSession}
          onTogglePinSession={handleTogglePinSession}
          onRenameSession={handleRenameSession}
        />

        <div className="main-pane">
          {isLumi ? (
          <header className="nav lumi-nav drag-region">
            <div className="lumi-nav-side no-drag">
              {!sidebarOpen && (
                <button className="sb-icon-btn" onClick={() => { cue('glass_slide'); setSidebarOpen(true); }} title="Mở lịch sử cuộc trò chuyện">
                  <PanelLeft size={17} />
                </button>
              )}
              {hasMessages && <Lumi size={30} light={lumi.lightInk} mood={lumiMood} className="lumi-pop-in" />}
              <LumiModeMenu modes={lumiModes} current={chatMode} onPick={(id) => { cue('blink'); setChatMode(id); }} />
            </div>
            <div className="lumi-nav-side no-drag">
              <button className="sb-icon-btn" onClick={handleNewChat} title="Cuộc trò chuyện mới"><Plus size={18} /></button>
              <button className="sb-icon-btn" onClick={() => openSettingsTab('keys')} aria-label="Cài đặt" title="Cài đặt"><Settings size={16} /></button>
              <span className="lumi-nav-sep" />
              <button className="win-btn" onClick={() => window.glassElectron?.minimize?.()} title="Thu nhỏ"><Minus size={14} /></button>
              <button className="win-btn" onClick={() => window.glassElectron?.maximize?.()} title="Phóng to"><Maximize2 size={12} /></button>
              <button className="win-btn close" onClick={() => closeApp()} title="Đóng"><X size={14} /></button>
            </div>
          </header>
          ) : (
          <header className="nav drag-region">
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }} className="no-drag">
              {!sidebarOpen && (
                <button
                  className="sb-icon-btn"
                  onClick={() => { cue('glass_slide'); setSidebarOpen(true); }}
                  title="Mở lịch sử cuộc trò chuyện"
                >
                  <PanelLeft size={17} />
                </button>
              )}
            </div>

            <nav className={`nav-links no-drag ${isRunning && activeRunMode === 'agent' ? 'nav-links-running' : ''}`}>
              {isRunning && activeRunMode === 'agent' ? (
                <>
                  <span className="timer-pill">
                    <Clock size={12} /> {clockText(run.remaining)}
                  </span>
                  {(agentStatus === 'running' || agentStatus === 'paused_user') && (
                    <button
                      className={`nav-cta ${agentStatus === 'paused_user' ? 'warn' : ''}`}
                      onClick={() => (agentStatus === 'paused_user' ? handleResumeUserAgent() : handlePauseAgent())}
                    >
                      {agentStatus === 'paused_user' ? (
                        <><Play size={12} /> Tiếp tục</>
                      ) : (
                        <><Pause size={12} /> Tạm dừng</>
                      )}
                    </button>
                  )}
                  <button
                    className="nav-cta"
                    onClick={() => {
                      cue('sleep_fade', 1320, 0.10);
                      togglePillMode(true);
                    }}
                    title="Thu nhỏ sang thanh Mini-Bar nổi"
                  >
                    <Minimize2 size={12} /> Thu nhỏ
                  </button>
                  <button className="nav-cta danger" onClick={handleStop}>
                    Dừng (Ctrl+Alt+K)
                  </button>
                </>
              ) : (
                <>
                  <button
                    className="nav-link"
                    onClick={() => {
                      setSettingsTab('roles');
                      setSettingsOpen(true);
                    }}
                  >
                    Model
                  </button>
                  <button
                    className="nav-link"
                    onClick={() => {
                      setSettingsTab('usage');
                      setSettingsOpen(true);
                    }}
                  >
                    Hạn mức
                  </button>
                  <button
                    className="nav-link"
                    onClick={() => {
                      setSettingsTab('appearance');
                      setSettingsOpen(true);
                    }}
                  >
                    Giao diện
                  </button>
                  <button
                    className="nav-link"
                    onClick={() => {
                      setSettingsTab('mcp');
                      setSettingsOpen(true);
                    }}
                  >
                    MCP
                  </button>
                  <button
                    className="nav-link"
                    onClick={() => {
                      setSettingsTab('keys');
                      setSettingsOpen(true);
                    }}
                  >
                    Cài đặt
                  </button>
                </>
              )}
            </nav>

            <div className="nav-right no-drag">

              <div className="win-btns">
                <button
                  className="win-btn"
                  onClick={() => {
                    cue('glass_slide', 1460, 0.11);
                    setLensOpen(true);
                  }}
                  title="Glass Lens — Nhìn màn hình phía sau (Ctrl+Shift+G)"
                >
                  <ScanEye size={13} />
                </button>
                <button
                  className="win-btn"
                  onClick={() => {
                    cue('sleep_fade', 1320, 0.10);
                    togglePillMode(true);
                  }}
                  title="Thu gọn thành thanh Mini-Bar nổi"
                >
                  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
                    <circle cx="12" cy="7" r="4.2" />
                    <rect x="4" y="14" width="16" height="7" rx="3.2" />
                  </svg>
                </button>
                <button
                  className={`win-btn ${glassAlwaysOnTop ? 'pinned' : ''}`}
                  onClick={handleTogglePinTop}
                  title={glassAlwaysOnTop ? 'Đang ghim nổi (bấm để tắt)' : 'Ghim luôn nổi trên cùng (Ghost Glass)'}
                >
                  <Pin size={13} />
                </button>
                <button
                  className="win-btn"
                  onClick={() => window.glassElectron?.minimize?.()}
                  title="Thu nhỏ"
                >
                  <Minus size={14} />
                </button>
                <button
                  className="win-btn"
                  onClick={() => window.glassElectron?.maximize?.()}
                  title="Phóng to"
                >
                  <Maximize2 size={12} />
                </button>
                <button
                  className="win-btn close"
                  onClick={() => closeApp()}
                  title="Đóng"
                >
                  <X size={14} />
                </button>
              </div>
            </div>
          </header>
          )}

          {isLumi && agentRunning && !(showProblem && !problem.later) && (
            <LumiDock
              mood={lumiMood}
              light={lumi.lightInk}
              label={pendingApproval ? 'Lumi đang xin duyệt' : run.guard ? run.guard.title : agentStatus === 'paused_user' ? 'Lumi đang tạm dừng' : agentStatus === 'paused_quota' ? 'Đang chờ nguồn AI' : 'Lumi đang xử lý'}
              detail={run.guard ? run.guard.body : statusText}
              held={Boolean(run.guard)}
              time={clockText(run.remaining)}
              paused={agentStatus === 'paused_user'}
              canPause={agentStatus === 'running' || agentStatus === 'paused_user'}
              onPause={handlePauseAgent}
              onResume={handleResumeUserAgent}
              onStop={handleStop}
              onMinimize={handleMinimizeToPill}
            />
          )}

          <div className={`workspace-split ${activeArtifact ? 'canvas-open' : ''}`}>
          <main className={`hero ${hasMessages ? 'has-messages' : ''} ${isRunning ? 'is-running' : ''}`}>
            {/* Lumi ở đây đứng thẳng trên hình nền nên màu mắt theo hình nền, không theo màu thẻ. */}
            {isLumi ? !hasMessages && (
              <LumiHome
                name={config?.settings?.user_name}
                slot={slot}
                seed={headlineIdx}
                mode={chatMode}
                light={lumi.wallpaper.light}
                mood={lumiMood}
                onPoke={flashLumi}
                onSuggest={(text) => {
                  setPrompt(text);
                  requestAnimationFrame(() => {
                    const el = composerRef.current;
                    el?.focus();
                    el?.setSelectionRange(text.length, text.length);
                  });
                }}
              />
            ) : (
              <h1 className="headline">{(HEADLINE_TEMPLATES[headlineIdx] || HEADLINE_TEMPLATES[0])((config?.settings?.user_name || '').trim())}</h1>
            )}

            <div className="chat-stage">
              {hasMessages && isRunning && activeRunMode === 'agent' && (
                <div className="live-badge">
                  <span className="live-dot" />
                  <span>Các agent đang trao đổi trực tiếp</span>
                </div>
              )}

              {isLumi && hasMessages && activeSession && (sessionMode(activeSession) === 'agent' || agentRunning) && (
                <button type="button" className="lumi-log-open no-drag" onClick={() => openLog()}><ListChecks size={14} /> Nhật ký Agent</button>
              )}

              {hasMessages && (
                <div className="chat-feed no-drag">
                  {messages.map((m, i) => {
                    // Thẻ của Lumi đang nói đúng nội dung này, không lặp lại ngay phía trên.
                    if (showProblem && problem.text && i === messages.length - 1 && m.content === problem.text) return null;
                    if (m.role === 'user') {
                      return (
                        <div className="msg user" key={i}>
                          <div className="bubble">
                            <div>{m.content}</div>
                            {Array.isArray(m.refPreviews) && m.refPreviews.length > 0 && (
                              <div className="msg-ref-strip">
                                {m.refPreviews.map((rp, rIdx) => (
                                  <img key={rIdx} src={rp.dataUrl} alt={rp.name} className="msg-ref-thumb clickable-img" title="Bấm để phóng to" onClick={() => openImageLightbox(rp)} />
                                ))}
                              </div>
                            )}
                          </div>
                          <User className="avatar-user" size={18} />
                        </div>
                      );
                    }
                    const roleKey = m.agent || 'vision';
                    return (
                      <div className={`msg assistant ${m.indent ? 'agent-reply' : ''}`} key={i}>
                        <span className={`avatar-orb ${roleKey}`} />
                        <div className="bubble">
                          <div className="agent-meta">
                            <span className={`agent-tag ${roleKey}`}>
                              {(isLumi && m.agentName === 'Dựng Web' ? 'Code Web' : m.agentName) || (roleKey === 'coord' ? 'Điều phối' : roleKey === 'mcp' ? 'MCP' : 'Vision')}
                            </span>
                            {m.target && <span className="agent-to">→ @{String(m.target).replace(/^@+/, '')}</span>}
                            {m.model && <span className="agent-to">· {m.model}</span>}
                            {m.search_duration_sec > 0 && (
                              <span className="timing-chip search">
                                <Globe size={10} /> Tìm kiếm {formatDuration(m.search_duration_sec)}
                              </span>
                            )}
                          </div>
                          {m.thinking && (
                            <details className="thinking-box">
                              <summary>
                                <span className="thinking-summary-inner">
                                  <span>Quá trình suy nghĩ</span>
                                  {m.thinking_duration_sec > 0 && (
                                    <span className="timing-chip think">
                                      <Clock size={10} /> {formatDuration(m.thinking_duration_sec)}
                                    </span>
                                  )}
                                </span>
                              </summary>
                              <div className="thinking-body">
                                <MarkdownView text={m.thinking} />
                              </div>
                            </details>
                          )}
                          <MarkdownView text={m.content} />
                          {m.streaming && <span className="stream-cursor" />}
                          {m.artifact && (
                            <button
                              className="artifact-open-btn"
                              onClick={() => setActiveArtifact(m.artifact)}
                            >
                              <Code2 size={13} /> Mở &quot;{m.artifact.title || 'Canvas'}&quot; ({m.artifact.language})
                            </button>
                          )}
                          {Array.isArray(m.exported_files) && m.exported_files.length > 0 && (
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                              {m.exported_files.map((ef, eidx) => (
                                <button
                                  key={eidx}
                                  className="artifact-open-btn"
                                  style={{ marginTop: 0 }}
                                  onClick={() => window.glassElectron?.openPath?.(ef.path)}
                                  title={ef.path}
                                >
                                  <FileDown size={13} /> Mở file: {ef.name}
                                </button>
                              ))}
                            </div>
                          )}
                          {m.folder_path && !m.streaming && (
                            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                              <button className="mini-btn" style={{ padding: '4px 9px', fontSize: 11.5 }} onClick={() => handleQuickExport(m, 'docx')}>
                                <FileDown size={12} /> Lưu Word
                              </button>
                              <button className="mini-btn" style={{ padding: '4px 9px', fontSize: 11.5 }} onClick={() => handleQuickExport(m, 'xlsx')}>
                                <FileDown size={12} /> Lưu Excel
                              </button>
                              <button className="mini-btn" style={{ padding: '4px 9px', fontSize: 11.5 }} onClick={() => handleQuickExport(m, 'html')}>
                                <FileDown size={12} /> Lưu HTML
                              </button>
                            </div>
                          )}
                          {genImgSrc(m.generated_image) && (
                            <div className="gen-img-card">
                              <img
                                className="gen-img-preview clickable-img"
                                src={genImgSrc(m.generated_image)}
                                alt="Ảnh do AI tạo"
                                title="Bấm để phóng to toàn màn hình"
                                onClick={() => openImageLightbox({ ...m.generated_image, src: genImgSrc(m.generated_image) })}
                              />
                              <div className="gen-img-actions">
                                <button
                                  className="mini-btn"
                                  onClick={() => handleDownloadGeneratedImage({ ...m.generated_image, src: genImgSrc(m.generated_image) })}
                                >
                                  <Download size={12} /> Tải ảnh
                                </button>
                                <button
                                  className="mini-btn"
                                  onClick={() => handleReuseGeneratedImage({ ...m.generated_image, src: genImgSrc(m.generated_image) })}
                                >
                                  <ImageIcon size={12} /> Dùng làm ảnh mẫu
                                </button>
                              </div>
                            </div>
                          )}
                          {m.screenshot && (
                            <img
                              className="shot-thumb"
                              src={`data:image/jpeg;base64,${m.screenshot}`}
                              alt="Ảnh chụp màn hình"
                            />
                          )}
                        </div>
                      </div>
                    );
                  })}

                  {pendingApproval && (
                    <div className="approval-bar">
                      <div style={{ fontWeight: 600 }}>
                        Xin duyệt bước {pendingApproval.step}: {pendingApproval.description}
                      </div>
                      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                        <button className="mini-btn peach" onClick={() => handleApprovalDecision('allow_once')}>
                          Cho phép lần này
                        </button>
                        {pendingApproval.action?.type !== 'run_command' && pendingApproval.action?.type !== 'delete_file' && (
                          <button className="mini-btn" onClick={() => handleApprovalDecision('allow_always')}>
                            Luôn luôn cho phép
                          </button>
                        )}
                        <button className="mini-btn danger" onClick={() => handleApprovalDecision('deny')}>
                          Không cho phép
                        </button>
                      </div>
                    </div>
                  )}

                  {showProblem && (
                    <ProblemCard
                      key={problem.kind}
                      problem={problem}
                      light={lumi.lightInk}
                      onSwitch={handleSwitchSource}
                      onRetry={problem.paused ? handleResumeQuota : handleSend}
                      onCheckKey={handleProblemKey}
                      onLater={(later) => patchRun(runId, { problem: problem.paused ? { ...problem, later } : null })}
                    />
                  )}
                  {!isLumi && quotaInfo && (
                    <div className="quota-strip">
                      <span>
                        {quotaInfo.kind === 'quota'
                          ? `Hết quota ${String(quotaInfo.provider || '').toUpperCase()} — Đổi API key rồi bấm Tiếp tục.`
                          : quotaInfo.message}
                      </span>
                      <div style={{ display: 'flex', gap: 8 }}>
                        <button
                          className="mini-btn"
                          onClick={() => {
                            setSettingsTab('keys');
                            setSettingsOpen(true);
                          }}
                        >
                          <Settings size={13} /> Đổi Key
                        </button>
                        <button className="mini-btn success" onClick={handleResumeQuota}>
                          <Play size={13} /> Tiếp tục
                        </button>
                      </div>
                    </div>
                  )}
                  {isRunning && !showProblem && !(activePhase === 'answering' && messages.length > 0 && messages[messages.length - 1]?.streaming && (messages[messages.length - 1]?.content?.length || 0) > 0) && (
                    <div className={`typing-pill ${activePhase || ''}`}>
                      {activePhase === 'searching' ? (
                        <Globe size={13} className="typing-icon" />
                      ) : activePhase === 'thinking' ? (
                        <Brain size={13} className="typing-icon" />
                      ) : (
                        <>
                          <span className="typing-dot" />
                          <span className="typing-dot" />
                          <span className="typing-dot" />
                        </>
                      )}
                      <span className="typing-label">
                        {agentStatus === 'paused_quota'
                          ? 'Tạm dừng — chờ đổi API key...'
                          : agentStatus === 'paused_user'
                          ? 'Đã tạm dừng'
                          : activePhase === 'searching'
                          ? 'Đang tìm kiếm...'
                          : activePhase === 'generating_image'
                            ? 'Đang tạo ảnh...'
                          : activePhase === 'thinking'
                            ? 'Đang suy nghĩ...'
                            : chatMode === 'chat'
                              ? 'Đang trả lời...'
                              : 'Đang xử lý...'}
                      </span>
                      {phaseStartTs > 0 && (
                        <span className="typing-timer">
                          <Clock size={11} /> {formatDuration(phaseElapsedSec)}
                        </span>
                      )}
                    </div>
                  )}
                  <div ref={feedEndRef} />
                </div>
              )}

              <div
                className={`card no-drag ${chatMode === 'chat' ? 'mode-chat' : 'mode-agent'} ${dragOverCard ? 'is-drag-over' : ''}`}
                onPointerMove={handleComposerMove}
                onDragEnter={handleCardDragEnter}
                onDragOver={handleCardDragOver}
                onDragLeave={handleCardDragLeave}
                onDrop={handleCardDrop}
              >
                {dragOverCard && (
                  <div className="drop-overlay" aria-hidden="true">
                    <Upload size={18} />
                    <span>{chatMode === 'image_gen' ? 'Thả ảnh vào đây để làm ảnh tham chiếu (tối đa 4)' : 'Thả ảnh hoặc tệp vào đây để đính kèm'}</span>
                  </div>
                )}
                <AtMentionMenu
                  visible={atMention.open}
                  query={atMention.query}
                  items={atItems}
                  activeIndex={atIndex}
                  loading={atLoading}
                  onHover={setAtIndex}
                  onSelect={handleSelectAtItem}
                />
                {isLumi && (
                  <>
                    {hasMessages && <LumiInInput size={34} light={lumi.lightInk} mood={lumiMood} />}
                    <LumiPlusMenu groups={lumiPlusGroups} />
                    {attachInput}
                    {refImageInput}
                  </>
                )}
                <textarea
                  ref={composerRef}
                  className="ph-input"
                  placeholder={
                    isLumi
                      ? voiceState === 'listening' ? 'Đang nghe, nói xong thì thả nút...' : voiceState === 'writing' ? 'Đang chép lời nói...' : LUMI_HINTS[chatMode]
                      : chatMode === 'chat'
                      ? 'Nhắn tin bình thường (gõ @ để gắn nhanh tệp/thư mục, /compact để nén ngữ cảnh)...'
                      : chatMode === 'image_gen'
                      ? 'Mô tả hình ảnh muốn tạo (dán hoặc tải ảnh tham chiếu bên dưới)...'
                      : chatMode === 'web_builder'
                      ? 'Mô tả website hoặc web app responsive muốn dựng...'
                      : chatMode === 'code_studio'
                      ? 'Mô tả bài toán cần viết code (Python, JS, C++...)'
                      : 'Mở Chrome tìm giá vàng hôm nay, hoặc gõ @ để trỏ nhanh tệp/thư mục...'
                  }
                  value={prompt}
                  onChange={(e) => handlePromptChange(e.target.value, e.target.selectionStart)}
                  onPaste={(e) => {
                    if (chatMode !== 'image_gen') return;
                    const items = Array.from(e.clipboardData?.items || []);
                    const imgFiles = items
                      .filter((it) => it.type && it.type.startsWith('image/'))
                      .map((it) => it.getAsFile())
                      .filter(Boolean);
                    if (imgFiles.length > 0) {
                      e.preventDefault();
                      handleAddRefImages(imgFiles);
                    }
                  }}
                  onKeyDown={(e) => {
                    if (atMention.open) {
                      if (e.key === 'ArrowDown') {
                        e.preventDefault();
                        setAtIndex((i) => (atItems.length ? (i + 1) % atItems.length : 0));
                        return;
                      }
                      if (e.key === 'ArrowUp') {
                        e.preventDefault();
                        setAtIndex((i) => (atItems.length ? (i - 1 + atItems.length) % atItems.length : 0));
                        return;
                      }
                      if (e.key === 'Escape') {
                        e.preventDefault();
                        setAtMention({ open: false, query: '', startIdx: -1, endIdx: -1 });
                        return;
                      }
                      if ((e.key === 'Enter' || e.key === 'Tab') && atItems.length > 0) {
                        e.preventDefault();
                        handleSelectAtItem(atItems[atIndex] || atItems[0]);
                        return;
                      }
                    }
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      handleSend();
                    }
                  }}
                />

                {chatMode === 'image_gen' && refImages.length > 0 && (
                  <div className="ref-img-strip">
                    {refImages.map((rf) => (
                      <div key={rf.id} className="ref-thumb" title={rf.name}>
                        <img src={rf.dataUrl} alt={rf.name} />
                        <button
                          type="button"
                          className="ref-thumb-del"
                          onClick={() => setRefImages((prev) => prev.filter((x) => x.id !== rf.id))}
                          aria-label="Xóa ảnh tham chiếu"
                        >
                          <X size={10} />
                        </button>
                      </div>
                    ))}
                  </div>
                )}

                {(attachedFile || selectedFolder) && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {selectedFolder && (
                      <div className="attach-pill" title={selectedFolder.path}>
                        <FolderOpen size={11.5} />
                        <span>{selectedFolder.name} ({selectedFolder.supported_count} tệp)</span>
                        <button onClick={() => setSelectedFolder(null)} aria-label="Bỏ thư mục">
                          <X size={11} />
                        </button>
                      </div>
                    )}
                    {attachedFile && (
                      <div className="attach-pill">
                        <span>{attachedFile.name}</span>
                        <button onClick={() => setAttachedFile(null)} aria-label="Bỏ tệp đính kèm">
                          <X size={11} />
                        </button>
                      </div>
                    )}
                  </div>
                )}

                {isLumi && lumiActive.length > 0 && (
                  <div className="lumi-active">
                    {lumiActive.map(({ icon: Icon, label, title, warn, onClick }) => (
                      <button type="button" key={label} className={warn ? 'warn' : ''} onClick={onClick} title={title}><Icon size={12} /> {label}</button>
                    ))}
                  </div>
                )}
                {isLumi ? sendButton : (
                <div className="tools">
                  <div className="chips">
                    <button
                      className={`chip ${chatMode !== 'chat' ? 'active' : ''}`}
                      onClick={handleCycleChatMode}
                      title={
                        isProMode
                          ? 'Nhấn để chuyển: Trò chuyện → Tạo ảnh → Agent → Dựng Web → Viết Code'
                          : 'Nhấn để chuyển: Trò chuyện → Tạo ảnh → Agent'
                      }
                    >
                      {chatMode === 'agent' ? (
                        <Bot size={11.5} />
                      ) : chatMode === 'web_builder' ? (
                        <Layout size={11.5} />
                      ) : chatMode === 'code_studio' ? (
                        <Code2 size={11.5} />
                      ) : chatMode === 'image_gen' ? (
                        <ImageIcon size={11.5} />
                      ) : (
                        <MessageCircle size={11.5} />
                      )}
                      {chatMode === 'agent'
                        ? 'Agent'
                        : chatMode === 'web_builder'
                        ? 'Dựng Web'
                        : chatMode === 'code_studio'
                        ? 'Viết Code'
                        : chatMode === 'image_gen'
                        ? 'Tạo ảnh'
                        : 'Trò chuyện'}
                    </button>
                    {isProMode && (chatMode === 'web_builder' || chatMode === 'code_studio') && (
                      <button
                        className={`chip ${activeArtifact ? 'active' : ''}`}
                        onClick={handleToggleCanvas}
                        title="Mở / Đóng khung xem trước và chạy mã Canvas"
                      >
                        <Code2 size={11.5} /> {activeArtifact ? 'Ẩn Canvas' : 'Mở Canvas'}
                      </button>
                    )}
                    {chatMode === 'agent' && (
                      <>
                        <button className="chip" onClick={handleCycleTime} title="Đổi giới hạn thời gian">
                          <Clock size={11.5} /> {TIME_PRESETS[timePresetIdx].label}
                        </button>
                        <button
                          className={`chip ${isFullAuto ? 'active' : ''}`}
                          onClick={handleToggleAutonomy}
                          title="Chuyển chế độ Tự động / Xin duyệt"
                        >
                          <Shield size={11.5} /> {isFullAuto ? 'Tự động' : 'Xin duyệt'}
                        </button>
                      </>
                    )}
                    {chatMode === 'image_gen' && (
                      <>
                        {refImageInput}
                        <button
                          className={`chip ${refImages.length > 0 ? 'active' : ''}`}
                          onClick={() => refInputRef.current?.click()}
                          title="Tải ảnh tham chiếu (tối đa 4 ảnh, hỗ trợ dán Ctrl+V)"
                        >
                          <ImageIcon size={11.5} /> Ảnh mẫu{refImages.length > 0 ? ` (${refImages.length}/4)` : ''}
                        </button>
                        <button
                          className="chip"
                          onClick={handleCycleAspect}
                          title="Đổi tỉ lệ khung hình ảnh tạo"
                        >
                          <Sparkles size={11.5} /> {imageAspect}
                        </button>
                        <button
                          className={`chip ${galleryOpen ? 'active' : ''}`}
                          onClick={() => {
                            const next = !galleryOpen;
                            setGalleryOpen(next);
                            if (next) refreshGallery();
                          }}
                          title="Mở thư viện ảnh đã tạo (generated_images)"
                        >
                          <Images size={11.5} /> Thư viện{galleryImages.length > 0 ? ` (${galleryImages.length})` : ''}
                        </button>
                      </>
                    )}
                    {chatMode === 'chat' && (
                      <>
                        <button
                          className={`chip ${chatSearch ? 'active' : ''}`}
                          onClick={() => setChatSearch((v) => !v)}
                          title="Tìm kiếm sâu thông tin mới nhất trên web"
                        >
                          <Globe size={11.5} /> Tìm kiếm
                        </button>
                        <button
                          className={`chip ${chatThinking ? 'active' : ''}`}
                          onClick={() => setChatThinking((v) => !v)}
                          title="Suy nghĩ chuyên sâu từng bước trước khi trả lời"
                        >
                          <Brain size={11.5} /> Suy nghĩ
                        </button>
                      </>
                    )}
                  </div>

                  <div className="right">
                    <button
                      className={`chip ${config?.settings?.key_roles_enabled ? 'active' : ''}`}
                      data-testid="key-mode-chip"
                      style={{ marginRight: 8, alignSelf: 'center' }}
                      onClick={() => {
                        setSettingsTab('keyroles');
                        setSettingsOpen(true);
                      }}
                      title={config?.settings?.key_roles_enabled
                        ? 'Chế độ Key API đang bật: 1 key Điều phối, các key khác là Sub-Agent (chỉ gọi khi cần). Bấm để chỉnh.'
                        : 'Chế độ Key API đang tắt. Bấm để bật: 1 key Điều phối, các key khác là Sub-Agent.'}
                    >
                      <KeyRound size={11.5} /> Key API
                    </button>
                    <button
                      className="model-btn"
                      onClick={() => {
                        setSettingsTab('roles');
                        setSettingsOpen(true);
                      }}
                    >
                      <span>{activeModelName}</span>
                      <ChevronDown size={11} />
                    </button>

                    {attachInput}
                    <button
                      className="attach-btn"
                      onClick={handlePickFolder}
                      title="Chọn thư mục tài liệu (Local Folder Agent)"
                      style={selectedFolder ? { color: 'var(--p-6ee7b7, #6ee7b7)' } : undefined}
                    >
                      <FolderOpen size={16} />
                    </button>
                    <button
                      className="attach-btn"
                      onClick={() => fileInputRef.current?.click()}
                      title="Đính kèm tệp"
                    >
                      <Paperclip size={16} />
                    </button>

                    {sendButton}
                  </div>
                </div>
                )}
              </div>
            </div>
          </main>
          {activeArtifact && (
            <CanvasPanel
              artifact={activeArtifact}
              onClose={() => setActiveArtifact(null)}
              onChangeArtifact={(updated) => setActiveArtifact(updated)}
            />
          )}
          </div>
        </div>
      </div>

      <SettingsModal
        open={settingsOpen}
        initialTab={settingsTab}
        config={config}
        onClose={() => setSettingsOpen(false)}
        onConfigChange={setConfig}
        onMinimizeToPill={() => togglePillMode(true)}
        onRunPlaybook={handleRunPlaybook}
        logSessions={isLumi && settingsOpen ? sessions.filter((s) => sessionMode(s) === 'agent').map((s) => ({ id: s.id, title: s.title, when: ago(s.updated_at) })) : []}
        onOpenLog={(id) => { setSettingsOpen(false); openSession(id); openLog(id); }}
        onReplayTour={() => { setSettingsOpen(false); handleNewChat(); setTouring(true); }}
      />

      {log && isLumi && !pillMode && (
        <LogPanel
          title={titleOf(log.sid)}
          entries={log.entries}
          run={runs[log.sid] || IDLE}
          light={lumi.lightInk}
          onClose={() => setLog(null)}
          onResume={agentStatus === 'paused_quota' ? handleResumeQuota : handleResumeUserAgent}
          onStop={handleStop}
          onDecide={handleApprovalDecision}
          onExport={exportLog}
          onCopy={copyLogSummary}
        />
      )}
      {touring && isLumi && <Tour light={lumi.lightInk} onDone={closeTour} />}
      {intro && isLumi && <Intro intro={intro} onDone={closeIntro} />}

      {lensOpen && (
        <div className="lens-overlay no-drag" onClick={() => setLensOpen(false)}>
          <div className="lens-card" onClick={(e) => e.stopPropagation()}>
            <div className="lens-row">
              <ScanEye size={18} color="#7dd3fc" />
              <input
                autoFocus
                className="lens-input"
                placeholder="Glass Lens — Hỏi về cửa sổ phía sau lớp kính (Enter để chụp và hỏi)..."
                value={lensPrompt}
                onChange={(e) => setLensPrompt(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') setLensOpen(false);
                  if (e.key === 'Enter') handleCaptureBehindAndSend(lensPrompt);
                }}
              />
              <button className="mini-btn" onClick={() => setLensOpen(false)}>ESC</button>
            </div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 7 }}>
              <button className="mini-btn peach" disabled={capturingScreen} onClick={() => handleCaptureBehindAndSend(lensPrompt || 'Hãy nhìn màn hình phía sau và tóm tắt nội dung chính giúp mình.')}>
                <Eye size={13} /> {capturingScreen ? 'Đang chụp...' : 'Nhìn màn hình phía sau'}
              </button>
              <button className="mini-btn" disabled={capturingScreen} onClick={() => handleCaptureBehindAndSend('Đọc bảng số liệu trên màn hình phía sau và trình bày thành bảng Markdown rõ ràng để xuất Excel.')}>
                Trích bảng số liệu
              </button>
              <button className="mini-btn" disabled={capturingScreen} onClick={() => handleCaptureBehindAndSend('Đọc đoạn lỗi / nội dung trên màn hình phía sau và hướng dẫn cách sửa ngắn gọn.')}>
                Đọc và sửa lỗi đang mở
              </button>
            </div>
          </div>
        </div>
      )}

      <ImageGalleryDrawer
        open={galleryOpen}
        images={galleryImages}
        galleryDir={galleryDir}
        loading={galleryLoading}
        onClose={() => setGalleryOpen(false)}
        onRefresh={refreshGallery}
        onOpenLightbox={(img) => openImageLightbox(img, galleryImages)}
        onReuseImage={handleReuseGeneratedImage}
        onDeleteImage={handleDeleteGalleryImage}
        onDownloadImage={handleDownloadGeneratedImage}
      />

      <ImageLightbox
        item={lightboxItem}
        items={lightboxItems}
        onClose={() => setLightboxItem(null)}
        onSelect={(img) => setLightboxItem(img)}
        onReuseImage={handleReuseGeneratedImage}
        onDownloadImage={handleDownloadGeneratedImage}
      />

      {trash && (
        <div className="toast undo-toast" role="status">
          <span>Đã xóa “{trash.title}”</span>
          <button type="button" className="no-drag" onClick={undoDelete}>Hoàn tác</button>
        </div>
      )}
      {isLumi && !intro && !pillMode && <LanMeet phones={phones} light={lumi.lightInk} />}
      {toast && !trash && <div className="toast">{toast}</div>}
    </div>
  );
}
