import React, { useMemo, useState } from 'react';
import { PanelLeft, Plus, Trash2, Pin, Pencil, Search, Check, X } from 'lucide-react';
import appLogo from '../assets/logo-glass-agent.png';

export default function ChatSidebar({
  sidebarOpen,
  onClose,
  onNewChat,
  sessions = [],
  activeSessionId,
  onSelectSession,
  onDeleteSession,
  onTogglePinSession,
  onRenameSession,
}) {
  const [searchQuery, setSearchQuery] = useState('');
  const [editingId, setEditingId] = useState(null);
  const [editingTitle, setEditingTitle] = useState('');

  const filteredSessions = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = !q
      ? sessions
      : sessions.filter((s) => {
          const t = String(s.title || '').toLowerCase();
          if (t.includes(q)) return true;
          const msgs = s.messages || [];
          return msgs.some((m) => String(m.content || '').toLowerCase().includes(q));
        });
    return [...list].sort((a, b) => {
      const pa = a.pinned ? 1 : 0;
      const pb = b.pinned ? 1 : 0;
      if (pa !== pb) return pb - pa;
      return (b.updated_at || 0) - (a.updated_at || 0);
    });
  }, [sessions, searchQuery]);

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
        <span className="sb-brand" style={{ display: "inline-flex", alignItems: "center", gap: 8 }}><img src={appLogo} alt="GlassAgent" style={{ width: 22, height: 22, borderRadius: 6, objectFit: "cover", flexShrink: 0 }} />GlassAgent</span>
        <button
          className="sb-icon-btn no-drag"
          onClick={onClose}
          title="Đóng thanh lịch sử"
        >
          <PanelLeft size={16} />
        </button>
      </div>

      <button className="sb-new no-drag" onClick={onNewChat}>
        <Plus size={15} /> Cuộc trò chuyện mới
      </button>

      <div className="sb-search-wrap no-drag">
        <Search size={13} className="sb-search-icon" />
        <input
          type="text"
          className="sb-search-input"
          placeholder="Tìm lịch sử chat..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
        />
        {searchQuery && (
          <button
            type="button"
            className="sb-search-clear"
            onClick={() => setSearchQuery('')}
            title="Xóa từ khóa"
          >
            <X size={12} />
          </button>
        )}
      </div>

      <div className="sb-label">
        Lịch sử {searchQuery ? `(${filteredSessions.length})` : ''}
      </div>

      <div className="sb-list no-drag">
        {filteredSessions.length === 0 && (
          <div className="sb-empty">
            {searchQuery ? 'Không tìm thấy cuộc trò chuyện nào.' : 'Chưa có cuộc trò chuyện nào.'}
          </div>
        )}
        {filteredSessions.map((s) => {
          const isEditing = editingId === s.id;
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
                  <span className="sb-title">
                    {s.pinned && <Pin size={11} className="sb-pin-mark" />}
                    <span className="sb-title-text">{s.title || 'Cuộc trò chuyện mới'}</span>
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
    </aside>
  );
}
