import React, { useEffect, useRef, useState } from 'react';
import {
  Menu,
  SquarePen,
  Clock,
  Shield,
  Paperclip,
  FolderOpen,
  FileDown,
  ArrowUp,
  Minus,
  Maximize2,
  Minimize2,
  X,
  User,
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
import { AUTO_MODELS, modelName } from './services/models';
import { initGlassMotion } from './utils/glassMotion';
import { LumiRing } from './lumi/LumiFly';
import SendButton from './lumi/SendButton';
import { LumiBackdrop, LumiDock, LumiHome, LumiModeMenu, LumiPlusMenu, LumiSuggest } from './lumi/LumiParts';
import { holdHintDone, showHoldHint } from './lumi/holdHint.mjs';
import Intro, { anotherIntro, nextIntro } from './lumi/Intro';
import ProblemCard from './lumi/ProblemCard';
import LogPanel from './lumi/LogPanel';
import { IDLE, clockText, desktopRunId, finished, isLive, reduceRun, sessionMode, syncRuns } from './runs.mjs';
import Tour from './lumi/Tour';
import { lumiSettings, useSlot } from './lumi/looks';
import { setLumiEyes, setLumiGaze, setLumiSaver } from './lumi/Lumi';
import { AppLock, Veil, isVeilKey } from './lumi/Veil';
import { lumiPortrait } from './lumi/portrait';
import LanMeet from './lumi/LanMeet';
import LumiAsk from './lumi/LumiAsk';
import { LocalChips, TimerStrip } from './lumi/LocalParts';
import CalmScreen from './lumi/CalmScreen';
import { CHIME, NOISES } from './lumi/calm.mjs';
import { NO_TIMERS, chipsFor, ringNote } from './lumi/timers.mjs';
import { sound, soundOptions } from './lumi/sound';
import Settings from './lumi/settings/Settings';
import LumiMiniBar from './lumi/LumiMiniBar';
import ChatSidebar, { ago } from './components/ChatSidebar';
import AtMentionMenu from './components/AtMentionMenu';
import MarkdownView from './components/MarkdownView';
import SkillOffer from './lumi/SkillOffer';
import CanvasPanel from './components/CanvasPanel';
import { ImageGalleryDrawer, ImageLightbox } from './components/ImageGalleryDrawer';

const TIME_PRESETS = [
  { label: '5 phút', sec: 300 },
  { label: '15 phút', sec: 900 },
  { label: '30 phút', sec: 1800 },
  { label: '60 phút', sec: 3600 },
  { label: 'Không giới hạn', sec: 0 },
];
const DEFAULT_TIME = 0; // 5 phút: đang ở mức này thì không hiện nhãn thời gian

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

const LUMI_HINT = 'Hỏi hoặc giao việc';
const CALM = { clock: 'Đồng hồ toàn màn hình', breathe: 'Thở thư giãn', workout: 'Bài tập theo hiệp', stretch: 'Giãn cổ và vai', devices: 'Thử camera và micro' };

/** Câu chào kế tiếp, luôn khác câu đang hiện: mỗi khung giờ có 7 hoặc 8 câu nên bước 1 đến 6 không quay về chỗ cũ. */
const nextGreeting = (seed) => seed + 1 + Math.floor(Math.random() * 6);

export default function App() {
  const [config, setConfig] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const [prompt, setPrompt] = useState('');
  const [voiceState, setVoiceState] = useState(''); // giữ nút gửi để nói: '' | 'listening' | 'writing'
  const [chatMode, setChatMode] = useState('agent');
  const [greetSeed, setGreetSeed] = useState(() => Math.floor(Math.random() * 1000));
  const [chatSearch, setChatSearch] = useState(false);
  const [chatThinking, setChatThinking] = useState(false);
  const [phones, setPhones] = useState([]);
  const [timers, setTimers] = useState(NO_TIMERS);
  const [calm, setCalm] = useState(null); // màn hình yên tĩnh đang mở: đồng hồ, nhịp thở, bài tập
  const [noise, setNoise] = useState(''); // tiếng nền đang phát
  const [bpm, setBpm] = useState(0); // máy đếm nhịp đang chạy
  const [veiled, setVeiled] = useState(false);
  const [unlocked, setUnlocked] = useState(false);
  const [browseSounds, setBrowseSounds] = useState(false);
  const [miniOrb, setMiniOrb] = useState(false);
  const [copiedChips, setCopiedChips] = useState(null); // gợi ý cho đoạn vừa copy, hiện hai phút
  const [localChips, setLocalChips] = useState(null); // gợi ý chạy tại máy, không tốn token AI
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
  const lastSentRef = useRef({});

  const [pillMode, setPillMode] = useState(false);
  const [pillTransition, setPillTransition] = useState('');
  const [summoned, setSummoned] = useState(0); // tăng mỗi lần bấm phím gọi Lumi, để ô nhập trong Mini-Bar lấy con trỏ
  const [quickSid, setQuickSid] = useState(''); // phiên vừa hỏi từ Mini-Bar, câu trả lời hiện ngay ở đó
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsTab, setSettingsTab] = useState('keys');
  const [toast, setToast] = useState('');
  const [lensOpen, setLensOpen] = useState(false);
  const [lensPrompt, setLensPrompt] = useState('');
  const [capturingScreen, setCapturingScreen] = useState(false);
  const [lumiFlash, setLumiFlash] = useState(null);
  const [composerFocus, setComposerFocus] = useState(false);
  const [holdHint, setHoldHint] = useState(showHoldHint);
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
  const dragDepthRef = useRef(0);
  const toastTimerRef = useRef(null);
  const pillModeRef = useRef(false);
  const quickSidRef = useRef('');
  const lockedRef = useRef(false);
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
      api.localActions().then((r) => setLocalChips(r.chips)).catch(() => {});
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
    if (!copiedChips) return undefined;
    const id = setTimeout(() => setCopiedChips(null), 120000);
    return () => clearTimeout(id);
  }, [copiedChips]);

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
            local: Boolean(evt.local),
            skill_offer: evt.skill_offer || '',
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
          sound.sfx(evt.others ? 'curious' : 'ask');
          notify(runSid, evt.others ? 'Lumi hỏi lại cho chắc' : 'Lumi cần bạn duyệt', evt.description || evt.request?.description || '');
          if (!here && !pillModeRef.current) showToast(`“${titleOf(runSid)}” ${evt.others ? 'đang hỏi lại bạn' : 'đang chờ bạn duyệt'}.`);
        } else if (evt.type === 'quota_paused') {
          if (!before.problem?.retrying) sound.sfx('pause');
          if (!evt.problem) showToast(evt.message || 'Hết quota API — hãy đổi key trong Cài đặt.');
          else if (!here && !before.problem?.retrying) showToast(`“${titleOf(runSid)}”: ${evt.problem.title}.`);
        } else if (evt.type === 'ai_recovered') {
          sound.sfx('sigh_relief');
          if (here) flashLumi('smile', 1600);
        } else if (evt.type === 'settings_changed') {
          setConfig(evt.config);
        } else if (evt.type === 'copied') {
          setCopiedChips(evt.chips);
        } else if (evt.type === 'timers') {
          setTimers(evt);
        } else if (evt.type === 'phone_notice') {
          const title = [evt.app, evt.device].filter(Boolean).join(' · ');
          const body = [evt.title, evt.text].filter(Boolean).join(': ');
          window.glassElectron?.notify?.({ title, body });
          if (!pillModeRef.current) showToast(`${title}: ${body}`.slice(0, 160));
        } else if (evt.type === 'timer_ring') {
          const note = ringNote(evt.item, Date.now());
          if (settingsRef.current?.notify_done !== false) window.glassElectron?.notify?.(note);
          showToast(`${note.title}: ${note.body}`);
        } else if (evt.type === 'run_finished' && evt.local) {
          // Việc làm ngay tại máy: không đụng tới nhạc và Mini-Bar của Agent đang chạy ở phiên khác.
          sound.sfx(evt.ok ? 'done' : 'confused_tilt');
          if (here && evt.ok) flashLumi('done', 2500);
          if (evt.ok && evt.pill && !pillModeRef.current) togglePillMode(true);
          if (evt.show?.what) showLocal(evt.show);
          if (!here && isLive(before)) showToast(`${evt.ok ? 'Đã xong' : 'Chưa làm được'}: “${titleOf(runSid)}”.`);
          api.listSessions().then((r) => takeSessions(r.sessions)).catch(() => {});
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
          if (pillModeRef.current && before.mode === 'agent' && !finishedWithIssue && runSid !== quickSidRef.current) {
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
          if (evt.timers) setTimers(evt.timers);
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
          if (!evt.problem || !here) showToast(evt.message || 'Đã xảy ra lỗi.');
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

  /** Thứ một tác vụ tại máy cần cửa sổ này hiện ra hoặc phát ra. */
  function showLocal(show) {
    const { what, kind } = show;
    if (what === 'noise') setNoise(sound.noise(kind) ? NOISES[kind] : '');
    else if (what === 'chime') sound.ring(CHIME);
    else if (what === 'beat') setBpm(sound.beat(show.bpm) ? show.bpm : 0);
    else if (what === 'veil') setVeiled(show.on);
    else if (what === 'temp') openTemp(show.on);
    else if (what === 'portrait') savePortrait();
    else if (what === 'pair' || what === 'sounds') {
      togglePillMode(false);
      setBrowseSounds(what === 'sounds');
      openSettingsTab(what === 'pair' ? 'mobile' : 'appearance');
    } else if (what === 'intro' || what === 'tour') {
      togglePillMode(false);
      setSettingsOpen(false);
      if (what === 'intro') setIntro(anotherIntro());
      else {
        openSession(null);
        setTouring(true);
      }
    }
    else if (what === 'minibar') {
      setMiniOrb(kind === 'orb');
      togglePillMode(kind !== 'big');
    } else if (what === 'face') {
      setLumiFlash(null);
      window.dispatchEvent(new CustomEvent('lumi-face', { detail: kind }));
    } else if (what === 'log') {
      togglePillMode(false);
      openLog(show.session);
    } else if (what === 'workout' && show.off) setCalm(null);
    else if (CALM[what]) {
      togglePillMode(false);
      setCalm({ ...show, title: CALM[what], key: Date.now() });
    }
  }

  /** Phiên tạm: backend tự xóa lúc đóng app; tắt thì xóa ngay. */
  async function openTemp(on) {
    try {
      if (on) {
        const { session } = await api.createSession('Phiên tạm', true);
        setSessions((prev) => [session, ...prev]);
        openSession(session.id);
        return;
      }
      const temps = sessionsRef.current.filter((s) => s.temp && !isLive(runsRef.current[s.id]));
      if (temps.some((s) => s.id === activeIdRef.current)) openSession(null);
      for (const s of temps) takeSessions((await api.deleteSession(s.id)).sessions);
    } catch (err) {
      showToast(err.message);
    }
  }

  async function savePortrait() {
    try {
      const { path } = await api.saveLumiPicture(await lumiPortrait({ light: lumi.lightInk, eyeColor: lumi.eyes }));
      showToast(`Đã lưu ảnh Lumi: ${path}`);
    } catch (err) {
      showToast(err.message);
    }
  }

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
    sound.sfx('wake_tap');
    openSession(null);
    setGreetSeed(nextGreeting);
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
      sound.sfx('pause');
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
      sound.sfx('resume');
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
    const nextIdx = (timePresetIdx + 1) % TIME_PRESETS.length;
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
      sound.sfx(nextMode === 'approve_each' ? 'shield_pulse' : 'blink');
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
        sound.sfx('file_drop');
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
    sound.sfx('file_drop');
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

    if (ok) sound.sfx('step');
    if (!ok) {
      showToast('Không gửi được lệnh qua WebSocket.');
      return;
    }

    // Auto-minimize is triggered only by backend plan_created for browser tasks
  }

  /** Gửi luôn một câu vào phiên mới, không qua ô nhập. Trả về mã phiên nếu gửi được. */
  async function sendQuick(say, label, mode) {
    if (!wsConnected) {
      showToast('Đang kết nối backend Python (127.0.0.1:8765)...');
      return '';
    }
    sound.sfx('step');
    try {
      const { session } = await api.createSession(label);
      setSessions((prev) => [session, ...prev]);
      openSession(session.id);
      appendMessageToSession(session.id, { role: 'user', content: say, ts: Date.now() });
      socketRef.current?.send({
        type: 'start_run', session_id: session.id, prompt: say, chat_mode: mode, autonomy_mode: config?.settings?.autonomy_mode || 'approve_each',
        time_limit_sec: TIME_PRESETS[timePresetIdx].sec,
      });
      return session.id;
    } catch (err) {
      showToast(err.message);
      return '';
    }
  }

  /** Gợi ý chạy tại máy. */
  const runChip = (chip) => sendQuick(chip.say, chip.label, chatMode === 'chat' ? 'chat' : 'agent');

  /** Câu hỏi gõ ngay trong Mini-Bar. */
  async function askFromMiniBar(text) {
    const sid = await sendQuick(text, text.slice(0, 48), 'agent');
    if (sid) {
      quickSidRef.current = sid;
      setQuickSid(sid);
    }
    return Boolean(sid);
  }

  async function cancelTimer(id) {
    try {
      setTimers((await api.cancelTimer(id)).timers);
    } catch (err) {
      showToast(err.message);
    }
  }

  async function handleStop() {
    if (activeRunMode === 'agent') sound.stopMusic();
    sound.sfx('reject_cancel');
    patchRun(runId, { ...finished(run), problem: null, broken: true });
    try {
      await api.stopAgent(runId);
    } catch (_) {}
  }

  async function handleApprovalDecision(decision) {
    try {
      await api.sendApproval(decision, runId);
      sound.sfx(decision === 'deny' ? 'reject_cancel' : 'approve_ok');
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
      sound.sfx('resume');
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
    const mod = modelName(activeRoleCfg?.model || (chatMode === 'image_gen' ? 'flux' : AUTO_MODELS[prov]));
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
  // Cài đặt nằm ở backend nên đến sau khung hình đầu; nhớ giao diện lần trước để không nháy sai màu.
  const [lastLook] = useState(() => {
    try { return JSON.parse(localStorage.getItem('glass.lastLook')) || {}; } catch { return {}; }
  });
  const lookSettings = config?.settings || lastLook;
  settingsRef.current = config?.settings;
  const slot = useSlot();
  const lumi = lumiSettings(lookSettings, { slot, mode: chatMode });
  setLumiEyes(lumi.eyes);
  setLumiSaver(Boolean(lookSettings.lumi_saver));
  setLumiGaze(lookSettings.lumi_gaze !== false);
  // below ~70% the whole window (text included) fades into the desktop behind it
  const glassOpacity = Math.max(70, Math.min(100, Number(config?.settings?.glass_opacity ?? 100) || 100));
  const glassBlur = config?.settings?.glass_blur ?? 14;
  const glassPrismaticRim = config?.settings?.glass_prismatic_rim !== false;
  const glassAlwaysOnTop = Boolean(config?.settings?.glass_always_on_top);
  const glassSound = config?.settings?.glass_sound !== false;
  const soundReady = Boolean(config);
  const soundOpts = JSON.stringify(soundOptions(config?.settings));

  useEffect(() => {
    if (soundReady) sound.configure(JSON.parse(soundOpts));
  }, [soundReady, soundOpts]);

  useEffect(() => {
    if (!soundReady) return;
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

  // Chuông: lời nhắc kêu một tiếng, hẹn giờ kêu ba lần, báo thức kêu tới khi tắt (tối đa hai phút).
  const ringKey = timers.ringing.map((r) => `${r.id}:${r.at}`).join();
  useEffect(() => {
    if (!ringKey) return undefined;
    const kinds = timers.ringing.map((r) => r.kind);
    let left = kinds.includes('alarm') ? 30 : kinds.every((k) => k === 'reminder') ? 1 : 3;
    const ring = () => {
      sound.sfx(kinds.every((k) => k === 'reminder') ? 'ask' : 'celebrate_long');
      left -= 1;
      if (!left) clearInterval(id);
    };
    const id = setInterval(ring, 4000);
    ring();
    return () => clearInterval(id);
  }, [ringKey]);

  // Tầng Đỏ mà mãi chưa ai xử lý thì nhắc thêm đúng một lần, êm hơn tiếng khóa đầu tiên.
  const redHeld = run.guard?.kind === 'red';
  useEffect(() => {
    if (!redHeld) return undefined;
    const t = setTimeout(() => sound.sfx('red_siren_calm'), 8000);
    return () => clearTimeout(t);
  }, [redHeld, runId]);

  useEffect(() => {
    const onKey = (e) => {
      if (e.ctrlKey && e.key === ',') {
        e.preventDefault();
        setSettingsOpen(true);
        return;
      }
      if (!isVeilKey(e)) return;
      e.preventDefault();
      setVeiled((v) => !v);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => window.glassElectron?.onSummon?.(({ open }) => {
    if (lockedRef.current) return; // đang khóa app thì chỉ hiện cửa sổ xin mở khóa
    if (open) {
      setMiniOrb(false);
      setSummoned((n) => n + 1);
    }
    togglePillMode(open);
  }), []);

  useEffect(() => window.glassElectron?.onOpenSession?.((id) => {
    window.glassElectron?.keepWindow?.();
    openSession(id);
    togglePillMode(false);
  }), []);

  useEffect(() => {
    window.glassElectron?.setWindowOpacity?.(glassOpacity / 100);
  }, [glassOpacity]);

  // Khóa ứng dụng: chỉ xét cài đặt lúc mở app, vừa bật khóa thì phiên đang dùng vẫn mở. Trước khi có cài đặt thì dựa vào lần chạy trước.
  const lockSetting = config ? Boolean(config.settings?.app_lock) : lastLook.app_lock;
  const lockAtOpen = useRef(null);
  if (lockAtOpen.current === null && config) lockAtOpen.current = lockSetting;
  const locked = !unlocked && Boolean(lockAtOpen.current ?? lockSetting);
  lockedRef.current = locked;

  const splashName = String(config?.settings?.user_name || '').trim();
  useEffect(() => {
    // Màn chào hiện trước khi giao diện chạy nên màu và tên phải nhớ từ lần trước.
    if (!config) return;
    const kept = Object.entries(config.settings || {}).filter(([k]) => k.startsWith('lumi_') || k === 'app_lock');
    try { localStorage.setItem('glass.lastLook', JSON.stringify(Object.fromEntries(kept))); } catch { /* không lưu được thì chỉ nháy màu */ }
    window.glassElectron?.rememberSplash?.({ look: lumi.look, name: splashName });
  }, [Boolean(config), lumi.look, lumi.wallpaper, splashName, config?.settings?.app_lock]);

  useEffect(() => {
    window.glassElectron?.setAlwaysOnTop?.(glassAlwaysOnTop);
  }, [glassAlwaysOnTop]);

  useEffect(() => {
    document.documentElement.style.setProperty('--glass-blur', `${glassBlur}px`);
  }, [glassBlur]);

  useEffect(() => {
    const unsub = window.glassElectron?.onOpenGlassLens?.(() => {
      sound.sfx('glass_slide');
      setLensOpen(true);
    });
    return () => {
      if (typeof unsub === 'function') unsub();
    };
  }, []);

  async function handleTogglePinTop() {
    if (!config) return;
    const next = !glassAlwaysOnTop;
    try {
      const res = await api.updateSettings({ glass_always_on_top: next });
      setConfig(res.config);
      sound.sfx(next ? 'gaze_lock' : 'blink');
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
      sound.sfx('file_drop');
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
    setGreetSeed(nextGreeting);
  }, [chatMode, activeSessionId]);

  useEffect(() => {
    if (!isProMode && chatMode === 'code_studio') {
      setChatMode('chat');
      setActiveArtifact(null);
    }
  }, [isProMode, chatMode]);

  const timeLimited = TIME_PRESETS[timePresetIdx].sec > 0;
  const lumiMood = pendingApproval ? 'ask'
    : problem ? (problem.retrying ? 'think' : problem.kind === 'auth' ? 'red_lock' : 'ask')
    : run.guard ? (run.guard.kind === 'red' ? 'red_lock' : 'freeze')
    : voiceState ? 'voice'
    : agentStatus === 'paused_user' || agentStatus === 'paused_quota' ? 'pause'
      : lumiFlash || (isRunning && activeRunMode === 'agent' ? (run.remaining === null ? 'infinite' : 'agent_timer') : isRunning ? 'think' : null);
  useEffect(() => {
    window.glassElectron?.setTrayState?.({
      text: run.guard ? run.guard.title : pendingApproval ? (pendingApproval.others ? 'Lumi đang hỏi lại' : 'Lumi đang xin duyệt') : agentStatus === 'paused_user' ? 'Lumi đang tạm dừng' : isRunning ? 'Lumi đang xử lý' : 'Lumi đang rảnh',
      running: isRunning,
      paused: agentStatus === 'paused_user',
      canPause: agentStatus === 'running' && activeRunMode === 'agent',
      mood: lumiMood,
      lan: phones.map((p) => `${p.device_name}${p.latency_ms ? ` · LAN ${p.latency_ms} ms` : ' · LAN'}`).join(', '),
      look: lumi.lightInk ? 'light' : 'dark',
      eyes: lumi.eyes,
    });
  }, [run.guard, pendingApproval, agentStatus, isRunning, activeRunMode, lumiMood, phones, lumi.lightInk, lumi.eyes]);
  const leavePill = () => { window.glassElectron?.keepWindow?.(); openSession(runId); togglePillMode(false); };
  const quickReply = quickSid && quickSid === runId && !isRunning ? (messages.findLast((m) => m.role !== 'user')?.content || '') : '';

  if (pillMode) {
    return (
      <LumiMiniBar
        run={run}
        timers={timers}
        note={lookSettings.mini_note || ''}
        orb={miniOrb}
        onOrb={setMiniOrb}
        look={lumi.look}
        light={lumi.lightInk}
        mood={lumiMood}
        canPause={activeRunMode === 'agent'}
        exiting={pillTransition === 'from-pill'}
        summoned={summoned}
        reply={quickReply}
        onAsk={askFromMiniBar}
        onLeave={() => togglePillMode(false)}
        onDecision={handleApprovalDecision}
        onResumeQuota={handleResumeQuota}
        onPause={handlePauseAgent}
        onResume={handleResumeUserAgent}
        onStop={handleStop}
        onExpand={leavePill}
      />
    );
  }

  function openSettingsTab(tab) {
    setSettingsTab(tab);
    setSettingsOpen(true);
    sound.sfx('glass_slide');
  }

  function replayTour() {
    setSettingsOpen(false);
    handleNewChat();
    setTouring(true);
  }

  /** Tiếng tạm biệt dài gần nửa giây nên cửa sổ đợi một nhịp rồi mới đóng. */
  function closeApp() {
    if (!glassSound) { window.glassElectron?.close?.(); return; }
    sound.stopMusic();
    sound.sfx('app_close');
    setTimeout(() => window.glassElectron?.close?.(), 380);
  }

  function handleMinimizeToPill() {
    sound.sfx('sleep_fade');
    togglePillMode(true);
  }

  function handleOpenLens() {
    sound.sfx('glass_slide');
    setLensOpen(true);
  }

  function handleToggleGallery() {
    const next = !galleryOpen;
    setGalleryOpen(next);
    if (next) {
      sound.sfx('glass_slide');
      refreshGallery();
    }
  }

  const agentRunning = isRunning && activeRunMode === 'agent';
  const showProblem = problem && !pendingApproval;
  // Nền trơn đúng màu chữ thì câu trả lời không cần khung.
  const onPlain = lumi.look !== 'liquid' && lumi.wallpaper.id === (lumi.lightInk ? 'white' : 'black');
  const windowButtons = (
    <>
      <button className="win-btn" onClick={() => window.glassElectron?.minimize?.()} title="Thu nhỏ"><Minus size={14} /></button>
      <button className="win-btn" onClick={() => window.glassElectron?.maximize?.()} title="Phóng to"><Maximize2 size={12} /></button>
      <button className="win-btn close" onClick={() => closeApp()} title="Đóng"><X size={14} /></button>
    </>
  );
  const linkedText = `Đang nối ${phones.map((p) => p.device_name).join(', ')}`;
  function fillPrompt(text) {
    setPrompt(text);
    requestAnimationFrame(() => {
      const el = composerRef.current;
      el?.focus();
      el?.setSelectionRange(text.length, text.length);
    });
  }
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
  const lumiPlusItems = [
    { label: 'Đính kèm', icon: Paperclip, onClick: () => fileInputRef.current?.click(), title: 'Đính kèm tệp' },
    { label: 'Thư mục', icon: FolderOpen, value: selectedFolder?.name || '', onClick: handlePickFolder, title: 'Chọn thư mục tài liệu (Local Folder Agent)' },
    { label: 'Màn hình phía sau', icon: ScanEye, onClick: handleOpenLens, title: 'Glass Lens — Nhìn màn hình phía sau (Ctrl+Shift+G)' },
    ...(chatMode === 'chat' ? [
      { label: 'Tìm kiếm', icon: Globe, toggle: true, active: chatSearch, onClick: () => setChatSearch((v) => !v), title: 'Tìm kiếm sâu thông tin mới nhất trên web' },
      { label: 'Suy nghĩ', icon: Brain, toggle: true, active: chatThinking, onClick: () => { if (!chatThinking) sound.sfx('ambient_zen_bg'); setChatThinking(!chatThinking); }, title: 'Suy nghĩ chuyên sâu từng bước trước khi trả lời' },
    ] : chatMode === 'image_gen' ? [
      { label: 'Ảnh mẫu', icon: ImageIcon, value: refImages.length ? `${refImages.length}/4` : '', onClick: () => refInputRef.current?.click(), title: 'Tải ảnh tham chiếu (tối đa 4 ảnh, hỗ trợ dán Ctrl+V)' },
      { label: 'Thư viện ảnh', icon: Images, value: galleryImages.length || '', onClick: handleToggleGallery, title: 'Mở thư viện ảnh đã tạo (generated_images)' },
    ] : canvasMode ? [
      { label: activeArtifact ? 'Ẩn Canvas' : 'Mở Canvas', icon: Code2, onClick: handleToggleCanvas, title: 'Mở / Đóng khung xem trước và chạy mã Canvas' },
    ] : []),
  ];
  const lumiPlusOptions = [
    ...(chatMode === 'agent' ? [
      { label: 'Giới hạn thời gian', icon: Clock, stay: true, value: TIME_PRESETS[timePresetIdx].label, onClick: handleCycleTime, title: 'Đổi giới hạn thời gian' },
      { label: 'Cách duyệt', icon: Shield, stay: true, value: isFullAuto ? 'Tự động' : 'Xin duyệt', onClick: handleToggleAutonomy, title: 'Chuyển chế độ Tự động / Xin duyệt' },
    ] : chatMode === 'image_gen' ? [
      { label: 'Tỉ lệ khung hình', icon: Sparkles, stay: true, value: imageAspect, onClick: handleCycleAspect, title: 'Đổi tỉ lệ khung hình ảnh tạo' },
    ] : []),
      { label: 'Model', icon: Sparkles, value: activeModelName, onClick: () => openSettingsTab('roles'), title: 'Chọn model cho từng việc' },
      { label: 'Key API', icon: KeyRound, active: keyRolesOn, value: keyRolesOn ? 'Đang bật' : 'Đang tắt', testId: 'key-mode-chip', onClick: () => openSettingsTab('keyroles'), title: 'Chế độ Key API: 1 key Điều phối, các key khác là Sub-Agent' },
      { label: 'Hạn mức', icon: Clock, onClick: () => openSettingsTab('usage'), title: 'Xem hạn mức đã dùng' },
      { label: 'Ghim luôn nổi trên cùng', icon: Pin, toggle: true, active: glassAlwaysOnTop, onClick: handleTogglePinTop, title: 'Ghim cửa sổ nổi trên cùng' },
      { label: 'Thu gọn thành Mini-Bar', icon: Minimize2, onClick: handleMinimizeToPill, title: 'Thu gọn thành thanh Mini-Bar nổi' },
  ];
  // Lựa chọn khác mặc định hiện ngay phía trên ô nhập, vì nút + che chúng đi.
  const lumiActive = [
    chatMode === 'chat' && chatSearch && { label: 'Tìm kiếm', icon: Globe, title: 'Đang bật Tìm kiếm, bấm để tắt', onClick: () => setChatSearch(false) },
    chatMode === 'chat' && chatThinking && { label: 'Suy nghĩ', icon: Brain, title: 'Đang bật Suy nghĩ, bấm để tắt', onClick: () => setChatThinking(false) },
    chatMode === 'agent' && timePresetIdx !== DEFAULT_TIME && { label: TIME_PRESETS[timePresetIdx].label, icon: Clock, title: timeLimited ? 'Agent dừng sau thời gian này, bấm để đổi' : 'Agent chạy tới khi xong việc, bấm để đổi', onClick: handleCycleTime },
    chatMode === 'agent' && isFullAuto && { label: 'Tự động', warn: true, icon: Shield, title: `Agent tự làm, ${config?.settings?.orange_ask === false ? 'không hỏi' : 'chỉ hỏi trước khi gửi, đăng, xóa, đặt mua hoặc chạy lệnh'}. Bấm để đổi`, onClick: handleToggleAutonomy },
    chatMode === 'image_gen' && imageAspect !== '1:1' && { label: imageAspect, icon: Sparkles, title: 'Tỉ lệ ảnh, bấm để đổi', onClick: handleCycleAspect },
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

  // Ảnh mẫu, tệp và thư mục đang gắn: đặt phía trên để ô nhập luôn là một viên thuốc.
  const attached = (
    <>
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
    </>
  );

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
          sound.sfx('file_drop');
        }
        e.target.value = '';
      }}
    />
  );
  const sendButton = (
    <SendButton
      ring={<LumiRing size={44} light={lumi.lightInk} mood={lumiMood} chatting={hasMessages} />}
      running={isRunning}
      onSend={handleSend}
      onState={(state) => {
        setVoiceState(state);
        if (state === 'listening') { sound.sfx('voice'); holdHintDone(); setHoldHint(false); }
        else if (state === 'writing') sound.sfx('voice_stop');
      }}
      onText={(text) => {
        setPrompt((p) => (p.trim() ? `${p.trimEnd()} ${text}` : text));
        composerRef.current?.focus();
      }}
      onError={showToast}
    />
  );

  return (
    <div className={`stage theme-pack-lumi lumi-${lumi.look} ${lumi.lightInk ? 'lumi-ink-dark' : 'lumi-ink-light'} ${lumi.wallpaper.light ? 'lumi-wp-light' : 'lumi-wp-dark'} ${onPlain ? 'lumi-plain' : ''} ${glassPrismaticRim ? 'prismatic-on' : ''} ${pillTransition === 'to-pill' ? 'stage-to-pill' : ''} ${pillTransition === 'stage-enter' ? 'stage-from-pill' : ''}`}>
      <LumiBackdrop wallpaper={lumi.wallpaper} mediaUrls={themeMediaUrls} />

      <div className="frame">
        <ChatSidebar
          sidebarOpen={sidebarOpen}
          onClose={() => setSidebarOpen(false)}
          sessions={trash ? sessions.filter((s) => s.id !== trash.id) : sessions}
          activeSessionId={activeSessionId}
          onSelectSession={openSession}
          runs={runs}
          onDeleteSession={handleDeleteSession}
          onTogglePinSession={handleTogglePinSession}
          onRenameSession={handleRenameSession}
          onOpenSettings={() => openSettingsTab('keys')}
        />

        <div className="main-pane">
          <header className="nav lumi-nav drag-region">
            <div className="lumi-nav-side no-drag">
              {!sidebarOpen && (
                <button className="sb-icon-btn" onClick={() => { sound.sfx('glass_slide'); setSidebarOpen(true); }} title="Mở lịch sử cuộc trò chuyện" data-testid="lumi-menu">
                  <Menu size={18} />
                </button>
              )}
              <LumiModeMenu modes={lumiModes} current={chatMode} onPick={(id) => { sound.sfx('blink'); setChatMode(id); }} />
              {phones.length > 0 && <span className="lumi-linked" role="img" aria-label={linkedText} title={linkedText} />}
            </div>
            <div className="lumi-nav-side no-drag">
              <button className="sb-icon-btn" onClick={handleNewChat} title="Cuộc trò chuyện mới"><SquarePen size={17} /></button>
              <span className="lumi-nav-gap" />
              {windowButtons}
            </div>
          </header>

          {agentRunning && !(showProblem && !problem.later) && (
            <LumiDock
              mood={lumiMood}
              light={lumi.lightInk}
              label={pendingApproval ? (pendingApproval.others ? 'Lumi đang hỏi lại' : 'Lumi đang xin duyệt') : run.guard ? run.guard.title : agentStatus === 'paused_user' ? 'Lumi đang tạm dừng' : agentStatus === 'paused_quota' ? 'Đang chờ nguồn AI' : 'Lumi đang xử lý'}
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
            {!hasMessages && (
              <LumiHome
                name={config?.settings?.user_name}
                slot={slot}
                seed={greetSeed}
                light={lumi.wallpaper.light}
                mood={lumiMood}
                onPoke={flashLumi}
              />
            )}

            <div className="chat-stage">
              {hasMessages && isRunning && activeRunMode === 'agent' && (
                <div className="live-badge">
                  <span className="live-dot" />
                  <span>Các agent đang trao đổi trực tiếp</span>
                </div>
              )}

              {hasMessages && activeSession && (sessionMode(activeSession) === 'agent' || agentRunning || messages.some((m) => m.local)) && (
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
                        <div className="bubble" title={[m.agentName, m.model].filter(Boolean).join(' · ')}>
                          <div className={`agent-meta ${m.search_duration_sec || m.local ? '' : 'plain'}`}>
                            <span className={`agent-tag ${roleKey}`}>
                              {(m.agentName === 'Dựng Web' ? 'Code Web' : m.agentName) || (roleKey === 'coord' ? 'Điều phối' : roleKey === 'mcp' ? 'MCP' : 'Vision')}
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
                          {m.skill_offer && <SkillOffer id={m.skill_offer} say={showToast} />}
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

                  {pendingApproval && <LumiAsk approval={pendingApproval} onDecide={handleApprovalDecision} />}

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

              <TimerStrip timers={timers} onCancel={cancelTimer} noise={noise} onNoiseOff={() => showLocal({ what: 'noise', kind: 'off' })} bpm={bpm} onBeatOff={() => showLocal({ what: 'beat' })} />
              {(lumiActive.length > 0 || refImages.length > 0 || attachedFile || selectedFolder) && (
                <div className="lumi-over no-drag">
                  {lumiActive.map(({ icon: Icon, label, title, warn, onClick }) => (
                    <button type="button" key={label} className={warn ? 'warn' : ''} onClick={onClick} title={title}><Icon size={12} /> {label}</button>
                  ))}
                  {attached}
                </div>
              )}
              {composerFocus && !hasMessages && !prompt && (
                <LumiSuggest mode={chatMode} onSuggest={fillPrompt}>
                  {(chatMode === 'agent' || chatMode === 'chat') && <LocalChips chips={chipsFor(localChips, slot, phones.length > 0, copiedChips)} onRun={runChip} />}
                </LumiSuggest>
              )}
              {holdHint && !hasMessages && !composerFocus && <div className="lumi-hold">Giữ ↑ hoặc Ctrl + phím cách để nói</div>}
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
                <LumiPlusMenu items={lumiPlusItems} options={lumiPlusOptions} optionsLabel={chatMode === 'agent' ? 'Tùy chọn Agent' : 'Tùy chọn'} />
                {attachInput}
                {refImageInput}
                <textarea
                  ref={composerRef}
                  className="ph-input"
                  placeholder={voiceState === 'listening' ? 'Đang nghe, nói xong thì thả nút...' : voiceState === 'writing' ? 'Đang chép lời nói...' : LUMI_HINT}
                  value={prompt}
                  onFocus={() => setComposerFocus(true)}
                  onBlur={() => setComposerFocus(false)}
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

                {sendButton}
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

      {settingsOpen && config && (
        <Settings
          initialTab={settingsTab} browseSounds={browseSounds} config={config} linked={phones.length > 0} windowButtons={windowButtons}
          onClose={() => { setSettingsOpen(false); setBrowseSounds(false); }}
          onConfigChange={setConfig}
          onMinimizeToPill={() => togglePillMode(true)}
          onRunPlaybook={handleRunPlaybook}
          onReplayTour={replayTour}
          logSessions={sessions.filter((s) => sessionMode(s) === 'agent' || (s.messages || []).some((m) => m.local)).map((s) => ({ id: s.id, title: s.title, when: ago(s.updated_at) }))}
          onOpenLog={(id) => { setSettingsOpen(false); openSession(id); openLog(id); }}
        />
      )}

      {log && !pillMode && (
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
      {calm && !pillMode && <CalmScreen key={calm.key} view={calm} light={lumi.lightInk} onClose={() => setCalm(null)} />}
      {touring && <Tour light={lumi.lightInk} onDone={closeTour} />}
      {intro && <Intro intro={intro} onDone={closeIntro} />}
      {veiled && <Veil light={lumi.lightInk} onClose={() => setVeiled(false)} />}
      {locked && <AppLock light={lumi.lightInk} onOpen={() => setUnlocked(true)} />}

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
      {!intro && !pillMode && <LanMeet phones={phones} light={lumi.lightInk} />}
      {toast && !trash && <div className="toast">{toast}</div>}
    </div>
  );
}
