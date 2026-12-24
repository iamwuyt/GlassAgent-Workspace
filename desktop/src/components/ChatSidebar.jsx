import React, { useEffect, useMemo, useRef, useState } from 'react';
import { PanelLeft, Settings, Trash2, Pin, Pencil, Search, Check, X } from 'lucide-react';
import { isLive, runBadge, sessionMode } from '../runs.mjs';

const FILTERS = [
  ['all', 'Tất cả'],
  ['chat', 'Chat', ['chat']],
  ['agent', 'Agent', ['agent']],
  ['image', 'Tạo ảnh', ['image_gen']],
  ['code', 'Code Web', ['web_builder', 'code_studio']],
];

/** Trạng thái cần người dùng làm gì đó thì ghi bằng chữ, còn lại chỉ là chấm màu. */
const NEEDS_WORDS = new Set(['ask', 'bad', 'pause']);

export function ago(sec) {
  const d = Math.max(0, Date.now() / 1000 - (sec || 0));
  if (d < 60) return 'Mới đây';
  if (d < 3600) return `${Math.floor(d / 60)} phút`;
  if (d < 86400) return `${Math.floor(d / 3600)} giờ`;
  return d < 172800 ? 'Hôm qua' : `${Math.floor(d / 86400)} ngày`;
}

export default function ChatSidebar({
  sidebarOpen,
  onClose,
  sessions = [],
  activeSessionId,
  onSelectSession,
  onDeleteSession,
  onTogglePinSession,
  onRenameSession,
  onOpenSettings,
  runs = {},
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [filter, setFilter] = useState('all');
  const [finding, setFinding] = useState(false);
  const footRef = useRef(null);
  // Hàng nút lọc chỉ hiện khi đang tìm, và ở lại chừng nào còn đang lọc.
  useEffect(() => {
    if (!finding || searchQuery || filter !== 'all') return undefined;
    const leave = (e) => { if (!footRef.current?.contains(e.target)) setFinding(false); };
    document.addEventListener('pointerdown', leave);
    return () => document.removeEventListener('pointerdown', leave);
  }, [finding, searchQuery, filter]);
  const modeOf = (s) => (isLive(runs[s.id]) ? runs[s.id].mode : sessionMode(s));
  const [editingId, setEditingId] = useState(null);
  const [editingTitle, setEditingTitle] = useState('');

  const filteredSessions = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const modes = FILTERS.find(([id]) => id === filter)[2];
    const inMode = modes ? sessions.filter((s) => modes.includes(modeOf(s))) : sessions;
    const list = !q
      ? inMode
      : inMode.filter((s) => {
          const t = String(s.title || '').toLowerCase();
          if (t.includes(q)) return true;
          const msgs = s.messages || [];
          return msgs.some((m) => String(m.content || '').toLowerCase().includes(q));
        });
    const asking = (s) => (['waiting_approval', 'paused_quota'].includes(runs[s.id]?.status) ? 1 : 0);
    return [...list].sort((a, b) => {
      // Phiên đang chờ người dùng luôn đứng đầu để không bị bỏ sót.
      if (asking(a) !== asking(b)) return asking(b) - asking(a);
      const pa = a.pinned ? 1 : 0;
      const pb = b.pinned ? 1 : 0;
      if (pa !== pb) return pb - pa;
      return (b.updated_at || 0) - (a.updated_at || 0);
    });
  }, [sessions, searchQuery, filter, runs]);

  function startRename(e, session) {
    e.stopPropagation();
    setEditingId(session.id);
    setEditingTitle(session.title || '');
  }

  function cancelRename(e) {
    if (e) e.stopPropagation();
    setEditingId(null);
    setEditingTitle('');
  }

  async function commitRename(e, sessionId) {
    if (e) e.stopPropagation();
    const clean = editingTitle.trim();
    setEditingId(null);
    setEditingTitle('');
    if (clean && onRenameSession) {
      await onRenameSession(sessionId, clean);
    }
  }

  return (
    <aside className={`left-sidebar ${sidebarOpen ? '' : 'collapsed'}`}>
      <div className="sb-head">
        <button
          className="sb-icon-btn no-drag"
          onClick={onClose}
          title="Đóng thanh lịch sử"
        >
          <PanelLeft size={16} />
        </button>
      </div>

      <div className="sb-list no-drag">
        {filteredSessions.length === 0 && (
          <div className="sb-empty">
            {searchQuery ? 'Không tìm thấy cuộc trò chuyện nào.' : filter === 'all' ? 'Chưa có cuộc trò chuyện nào.' : 'Chưa có phiên nào thuộc nhóm này.'}
          </div>
        )}
        {filteredSessions.map((s) => {
          const isEditing = editingId === s.id;
          const badge = runBadge(runs[s.id]);
          return (
            <div
              key={s.id}
              className={`sb-item ${s.id === activeSessionId ? 'active' : ''} ${s.pinned ? 'is-pinned' : ''}`}
              onClick={() => !isEditing && onSelectSession(s.id)}
            >
              {isEditing ? (
                <div className="sb-rename-row" onClick={(e) => e.stopPropagation()}>
                  <input
                    type="text"
                    className="sb-rename-input"
                    value={editingTitle}
                    autoFocus
                    onChange={(e) => setEditingTitle(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') commitRename(e, s.id);
                      if (e.key === 'Escape') cancelRename(e);
                    }}
                  />
                  <button
                    type="button"
                    className="sb-act-btn ok"
                    onClick={(e) => commitRename(e, s.id)}
                    title="Lưu tên"
                  >
                    <Check size={12} />
                  </button>
                  <button
                    type="button"
                    className="sb-act-btn"
                    onClick={cancelRename}
                    title="Hủy"
                  >
                    <X size={12} />
                  </button>
                </div>
              ) : (
                <>
                  <span className="sb-text">
                    <span className="sb-title">
                      {s.pinned && <Pin size={11} className="sb-pin-mark" />}
                      <span className="sb-title-text">{s.title || 'Cuộc trò chuyện mới'}</span>
                    </span>
                    {badge && NEEDS_WORDS.has(badge[1]) && <span className={`sb-run ${badge[1]}`} title={badge[0]}>{badge[0]}</span>}
                  </span>
                  <span className="sb-when">
                    {ago(s.updated_at)}
                    {badge && !NEEDS_WORDS.has(badge[1]) && <i className={`sb-run ${badge[1]}`} role="img" aria-label={badge[0]} title={badge[0]} />}
                  </span>
                  <div className="sb-item-actions">
                    <button
                      type="button"
                      className={`sb-act-btn ${s.pinned ? 'pinned' : ''}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        onTogglePinSession?.(s.id, !s.pinned);
                      }}
                      title={s.pinned ? 'Bỏ ghim' : 'Ghim lên đầu'}
                    >
                      <Pin size={12} />
                    </button>
                    <button
                      type="button"
                      className="sb-act-btn"
                      onClick={(e) => startRename(e, s)}
                      title="Đổi tên"
                    >
                      <Pencil size={12} />
                    </button>
                    <button
                      type="button"
                      className="sb-act-btn danger"
                      onClick={(e) => onDeleteSession(e, s.id)}
                      title="Xóa cuộc trò chuyện"
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                </>
              )}
            </div>
          );
        })}
      </div>

      <div className="sb-bottom no-drag" ref={footRef}>
        {finding && (
          <div className="sb-filters" role="group" aria-label="Lọc theo chế độ">
            {FILTERS.map(([id, name]) => (
              <button type="button" key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>{name}</button>
            ))}
          </div>
        )}
        <div className="sb-foot">
          <div className="sb-search-wrap">
            <Search size={14} className="sb-search-icon" />
            <input
              type="text"
              className="sb-search-input"
              placeholder="Tìm"
              aria-label="Tìm tên phiên hoặc nội dung"
              onFocus={() => setFinding(true)}
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            {searchQuery && (
              <button type="button" className="sb-search-clear" onClick={() => setSearchQuery('')} title="Xóa từ khóa"><X size={12} /></button>
            )}
          </div>
          <button type="button" className="sb-icon-btn" onClick={onOpenSettings} aria-label="Cài đặt" title="Cài đặt (Ctrl + ,)"><Settings size={17} /></button>
        </div>
      </div>
    </aside>
  );
}
