import React, { useEffect, useRef, useState } from 'react';
import { ChevronLeft, X } from 'lucide-react';
import { api } from '../../services/api';
import { linkTarget } from '../guide.mjs';
import { lumiSettings } from '../looks';
import { KeyRolesPage, KeysPage, ModelPage, UsagePage } from './ai';
import { LogPage, LookPage, SafetyPage, UpdatePage } from './basics';
import { BugPage } from './bugs';
import DevicesPage from './devices';
import { GuidePage } from './guide';
import { LearnedPage } from './learned';
import { McpPage } from './mcp';
import { PARENT, SETTINGS_LIST, TITLES } from './pages.mjs';
import { DailyPage, SchedulesPage, SkillsPage } from './skills';

const PAGES = {
  roles: ModelPage, keys: KeysPage, keyroles: KeyRolesPage, usage: UsagePage, mobile: DevicesPage, safety: SafetyPage, appearance: LookPage,
  skills: SkillsPage, daily: DailyPage, schedules: SchedulesPage, mcp: McpPage, memories: LearnedPage, logs: LogPage, guide: GuidePage, bugs: BugPage, update: UpdatePage,
};

/** Cài đặt chiếm cả cửa sổ: danh sách bên trái, một trang bên phải. */
export default function Settings({ initialTab, browseSounds = false, config, linked, windowButtons, onClose, onConfigChange, onMinimizeToPill, onRunPlaybook, onReplayTour, logSessions, onOpenLog }) {
  const [at, setAt] = useState({ tab: initialTab, sounds: browseSounds, topic: null });
  const [note, setNote] = useState(null);
  const pane = useRef(null);
  const { tab } = at;

  useEffect(() => { setAt({ tab: initialTab, sounds: browseSounds, topic: null }); }, [initialTab, browseSounds]);
  useEffect(() => { pane.current.scrollTop = 0; setNote(null); }, [tab, at.topic]);
  useEffect(() => {
    const onEsc = (e) => { if (e.key === 'Escape') { e.preventDefault(); onClose(); } };
    window.addEventListener('keydown', onEsc);
    return () => window.removeEventListener('keydown', onEsc);
  }, [onClose]);
  useEffect(() => {
    if (!note?.ok) return undefined; // lỗi thì để tới khi người dùng đóng hoặc sang trang khác
    const t = setTimeout(() => setNote(null), 6000);
    return () => clearTimeout(t);
  }, [note]);

  const say = (text, ok = false) => setNote({ text, ok });
  /** Chạy một việc gọi backend; hỏng thì báo ngay ở cuối trang. */
  const attempt = async (job) => { try { await job(); } catch (err) { say(err.message); } };
  const go = (next) => setAt({ tab: next, sounds: false, topic: null });
  const Current = PAGES[tab];
  const up = PARENT[tab];

  return (
    <div className="set no-drag" role="dialog" aria-label="Cài đặt">
      <nav aria-label="Mục cài đặt">
        <button type="button" className="set-close" onClick={onClose} aria-label="Đóng cài đặt"><ChevronLeft size={18} /> Cài đặt</button>
        {SETTINGS_LIST.map((group) => (
          <div key={group[0]}>
            {group.map((id) => (
              <button type="button" key={id} aria-current={id === tab || id === up ? 'page' : undefined} onClick={() => go(id)}>
                {TITLES[id]}{id === 'mobile' && linked && <i className="set-dot ok" role="img" aria-label="Đang nối" />}
              </button>
            ))}
          </div>
        ))}
      </nav>
      <div className="set-top drag-region"><span className="no-drag">{windowButtons}</span></div>
      <main ref={pane}>
        <Current
          key={tab} title={TITLES[tab]} back={up && TITLES[up]} onBack={() => go(up)} go={go} say={say} attempt={attempt}
          config={config} setConfig={onConfigChange} patch={(change) => attempt(async () => onConfigChange((await api.updateSettings(change)).config))}
          light={lumiSettings(config.settings).lightInk} close={onClose} onMinimizeToPill={onMinimizeToPill} onRunPlaybook={onRunPlaybook} onReplayTour={onReplayTour}
          browseSounds={at.sounds} topic={at.topic} setTopic={(topic) => setAt({ ...at, topic })}
          onLink={(to) => { const next = linkTarget(to); setAt({ tab: next.tab, sounds: next.sounds, topic: null }); }}
          sessions={logSessions} onOpen={onOpenLog} lastSession={logSessions[0]}
        />
      </main>
      {note && (
        <div className={`set-note ${note.ok ? 'ok' : 'bad'}`} role={note.ok ? 'status' : 'alert'}>
          <i className={`set-dot ${note.ok ? 'ok' : 'bad'}`} /><span>{note.text}</span>
          <button type="button" className="set-icon" aria-label="Đóng thông báo" onClick={() => setNote(null)}><X size={14} /></button>
        </div>
      )}
    </div>
  );
}
