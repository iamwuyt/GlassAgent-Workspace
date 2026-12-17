import React, { useEffect } from 'react';
import {
  X,
  Download,
  Image as ImageIcon,
  Trash2,
  FolderOpen,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  Maximize2,
} from 'lucide-react';

function formatBytes(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

export function ImageGalleryDrawer({
  open,
  images = [],
  galleryDir = '',
  loading = false,
  onClose,
  onRefresh,
  onOpenLightbox,
  onReuseImage,
  onDeleteImage,
  onDownloadImage,
}) {
  if (!open) return null;

  return (
    <aside className="gallery-drawer no-drag" aria-label="Thư viện ảnh đã tạo">
      <div className="gallery-head">
        <div className="gallery-title">
          <ImageIcon size={15} />
          <span>Thư viện ảnh</span>
          <span className="gallery-count">{images.length}</span>
        </div>
        <div className="gallery-head-btns">
          {galleryDir && (
            <button
              className="gallery-icon-btn"
              onClick={() => window.glassElectron?.openPath?.(galleryDir)}
              title="Mở thư mục generated_images"
            >
              <FolderOpen size={14} />
            </button>
          )}
          <button
            className="gallery-icon-btn"
            onClick={onRefresh}
            title="Làm mới danh sách"
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'spin-icon' : ''} />
          </button>
          <button className="gallery-icon-btn" onClick={onClose} title="Đóng thư viện">
            <X size={15} />
          </button>
        </div>
      </div>

      <div className="gallery-body">
        {images.length === 0 ? (
          <div className="gallery-empty">
            <ImageIcon size={26} />
            <span>{loading ? 'Đang tải...' : 'Chưa có ảnh nào được tạo.'}</span>
          </div>
        ) : (
          <div className="gallery-grid">
            {images.map((img) => (
              <div key={img.filename} className="gallery-card">
                <button
                  type="button"
                  className="gallery-thumb-btn"
                  onClick={() => onOpenLightbox(img)}
                  title="Bấm để phóng to toàn màn hình"
                >
                  <img src={img.src} alt={img.filename} loading="lazy" />
                  <span className="gallery-zoom-badge">
                    <Maximize2 size={11} />
                  </span>
                </button>
                <div className="gallery-card-foot">
                  <span className="gallery-meta" title={img.filename}>
                    {formatBytes(img.size)}
                  </span>
                  <div className="gallery-card-actions">
                    <button
                      type="button"
                      className="gallery-act-btn"
                      onClick={() => onReuseImage(img)}
                      title="Dùng làm ảnh mẫu"
                    >
                      <ImageIcon size={12} />
                    </button>
                    <button
                      type="button"
                      className="gallery-act-btn"
                      onClick={() => onDownloadImage(img)}
                      title="Tải xuống"
                    >
                      <Download size={12} />
                    </button>
                    <button
                      type="button"
                      className="gallery-act-btn danger"
                      onClick={() => onDeleteImage(img.filename)}
                      title="Xóa ảnh"
                    >
                      <Trash2 size={12} />
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}

export function ImageLightbox({
  item,
  items = [],
  onClose,
  onSelect,
  onReuseImage,
  onDownloadImage,
}) {
  const currentIdx = item ? items.findIndex((x) => x.src === item.src) : -1;
  const canNav = items.length > 1 && currentIdx >= 0;

  useEffect(() => {
    if (!item) return;
    function onKey(e) {
      if (e.key === 'Escape') onClose();
      if (!canNav) return;
      if (e.key === 'ArrowLeft') {
        const prev = (currentIdx - 1 + items.length) % items.length;
        onSelect(items[prev]);
      } else if (e.key === 'ArrowRight') {
        const next = (currentIdx + 1) % items.length;
        onSelect(items[next]);
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [item, canNav, currentIdx, items, onClose, onSelect]);

  if (!item) return null;

  return (
    <div className="lightbox-overlay no-drag" onClick={onClose} role="dialog" aria-modal="true">
      <div className="lightbox-shell" onClick={(e) => e.stopPropagation()}>
        <button className="lightbox-close" onClick={onClose} title="Đóng (ESC)">
          <X size={18} />
        </button>

        {canNav && (
          <button
            className="lightbox-nav prev"
            onClick={() => onSelect(items[(currentIdx - 1 + items.length) % items.length])}
            title="Ảnh trước (←)"
          >
            <ChevronLeft size={22} />
          </button>
        )}

        <div className="lightbox-stage">
          <img src={item.src} alt={item.filename || 'Ảnh phóng to'} className="lightbox-img" />
        </div>

        {canNav && (
          <button
            className="lightbox-nav next"
            onClick={() => onSelect(items[(currentIdx + 1) % items.length])}
            title="Ảnh tiếp theo (→)"
          >
            <ChevronRight size={22} />
          </button>
        )}

        <div className="lightbox-bar">
          <span className="lightbox-name" title={item.filename || ''}>
            {item.filename || 'Ảnh tạo bởi AI'}
            {canNav ? ` · ${currentIdx + 1}/${items.length}` : ''}
          </span>
          <div className="lightbox-actions">
            <button className="mini-btn" onClick={() => onDownloadImage(item)}>
              <Download size={13} /> Tải xuống
            </button>
            <button
              className="mini-btn peach"
              onClick={() => {
                onReuseImage(item);
                onClose();
              }}
            >
              <ImageIcon size={13} /> Dùng làm ảnh mẫu
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
