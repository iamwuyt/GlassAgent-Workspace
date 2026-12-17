import React from 'react';
import { FolderOpen, FileText } from 'lucide-react';

export default function AtMentionMenu({
  visible,
  query,
  items = [],
  activeIndex = 0,
  loading = false,
  onSelect,
  onHover,
}) {
  if (!visible) return null;

  return (
    <div className="at-mention-pop no-drag" role="listbox" aria-label="Đính kèm nhanh tệp hoặc thư mục">
      <div className="at-mention-head">
        <span>Đính kèm nhanh tệp và thư mục</span>
        <span className="at-mention-hint">
          {query ? `@${query}` : '↑↓ chọn · Enter gắn · Esc đóng'}
        </span>
      </div>
      {loading && items.length === 0 ? (
        <div className="at-mention-empty">Đang quét nhanh...</div>
      ) : items.length === 0 ? (
        <div className="at-mention-empty">Không tìm thấy tệp hoặc thư mục khớp "{query}".</div>
      ) : (
        <div className="at-mention-list">
          {items.map((item, idx) => (
            <button
              key={item.path}
              type="button"
              className={`at-mention-item ${idx === activeIndex ? 'active' : ''}`}
              onMouseEnter={() => onHover?.(idx)}
              onMouseDown={(e) => {
                e.preventDefault();
                onSelect?.(item);
              }}
            >
              <span className={`at-mention-ico ${item.is_dir ? 'is-dir' : ''}`}>
                {item.is_dir ? <FolderOpen size={14} /> : <FileText size={14} />}
              </span>
              <span className="at-mention-main">
                <span className="at-mention-name">{item.name}</span>
                <span className="at-mention-meta">
                  {item.parent}
                  {!item.is_dir && item.size_kb ? ` · ${item.size_kb} KB` : item.is_dir ? ' · Thư mục' : ''}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
