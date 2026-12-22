import React, { useEffect, useRef, useState } from 'react';
import { Image as ImageIcon, Film, FolderOpen, Send, X, ArrowDownLeft, ArrowUpRight } from 'lucide-react';
import { api, buildMediaUrl } from '../services/api';

const ACCEPT = 'image/*,video/*,.heic,.heif,.dng,.mkv,.mts,.flv';
const ACTIVE = ['sent', 'waiting', 'running', 'saving'];
const hintStyle = { fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .74)', lineHeight: 1.45 };
const ellipsis = { overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' };

/** Đang chạy, lỗi, đang chờ (tệp sắp tới lượt trước), rồi tới tệp đã xong mới nhất. */
function displayOrder(list) {
  const running = list.filter((t) => t.state === 'running' || t.state === 'saving');
  const failed = list.filter((t) => t.state === 'error');
  const waiting = list.filter((t) => t.state === 'sent' || t.state === 'waiting').reverse();
  return [...running, ...failed, ...waiting, ...list.filter((t) => t.state === 'done' || t.state === 'canceled')];
}

function fmtSize(n) {
  if (!n) return '0 KB';
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`;
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${(n / 1024 ** 3).toFixed(2)} GB`;
}

/** Tệp điện thoại gửi cho nhau đi qua PC: ghi rõ từ máy nào sang máy nào. */
function doneText(t, inbound) {
  if (!inbound) return t.from_name ? `Đã chuyển từ ${t.from_name} sang ${t.device}` : `Đã gửi tới ${t.device}`;
  if (t.path) return `Đã nhận từ ${t.device}`;
  return `${t.device} gửi cho ${(t.relay_to || []).join(', ')}`;
}

function stateText(t) {
  const inbound = t.direction === 'in';
  switch (t.state) {
    case 'running':
      return `${fmtSize(t.done)} / ${t.size ? fmtSize(t.size) : '?'}`;
    case 'saving':
      return 'Điện thoại đang lưu...';
    case 'done':
      return `${fmtSize(t.size)} · ${doneText(t, inbound)}`;
    case 'error':
      return t.error || 'Lỗi';
    case 'canceled':
      return 'Đã hủy';
    default:
      return 'Đang chờ điện thoại...';
  }
}

function Thumb({ t }) {
  const [failed, setFailed] = useState(false);
  const canShow = t.kind === 'image' && !failed && (t.direction === 'out' || t.state === 'done');
  const Icon = t.kind === 'video' ? Film : ImageIcon;
  return (
    <div
      style={{ width: 38, height: 38, borderRadius: 8, overflow: 'hidden', flexShrink: 0, background: 'rgb(var(--ink, 255 255 255) / .1)', display: 'grid', placeItems: 'center' }}
    >
      {canShow ? (
        <img
          src={buildMediaUrl(`/api/mobile/files/thumb/${t.id}`)}
          alt=""
          loading="lazy"
          onError={() => setFailed(true)}
          style={{ width: '100%', height: '100%', objectFit: 'cover' }}
        />
      ) : (
        <Icon size={17} />
      )}
    </div>
  );
}

/** Gửi ảnh, video xuống điện thoại và xem tệp điện thoại gửi lên (dữ liệu đi qua Wi-Fi, không qua Internet). */
export default function MobileFilesCard({ clients = [] }) {
  const [info, setInfo] = useState(null);
  const [target, setTarget] = useState('');
  const [err, setErr] = useState('');
  const [over, setOver] = useState(false);
  const inputRef = useRef(null);
  const mounted = useRef(true);

  const connected = clients.length > 0;
  const deviceId = clients.some((c) => c.id === target) ? target : clients[0]?.id;

  async function load() {
    try {
      const res = await api.mobileFiles();
      if (mounted.current) setInfo(res);
    } catch (e) {
      if (mounted.current) setErr(e.message);
    }
  }

  useEffect(() => {
    mounted.current = true;
    load();
    const timer = setInterval(load, 5000);
    function onMobile(e) {
      const evt = e.detail || {};
      if (evt.type !== 'mobile_file') return;
      setInfo((prev) => {
        if (!prev) return prev;
        const known = prev.transfers.some((t) => t.id === evt.transfer.id);
        const transfers = known
          ? prev.transfers.map((t) => (t.id === evt.transfer.id ? evt.transfer : t))
          : [evt.transfer, ...prev.transfers];
        return { ...prev, transfers };
      });
    }
    window.addEventListener('glass-mobile', onMobile);
    return () => {
      mounted.current = false;
      clearInterval(timer);
      window.removeEventListener('glass-mobile', onMobile);
    };
  }, []);

  async function run(fn) {
    setErr('');
    try {
      await fn();
    } catch (e) {
      setErr(e.message);
    }
  }

  function sendFiles(fileList) {
    const paths = Array.from(fileList || [])
      .map((f) => window.glassElectron?.getPathForFile?.(f) || '')
      .filter(Boolean);
    if (!paths.length) return;
    run(async () => {
      const res = await api.mobileSendFiles(paths, deviceId);
      if (res.rejected.length) setErr(res.rejected.slice(0, 3).map((r) => `${r.name}: ${r.reason}`).join(' · '));
      await load();
    });
  }

  const pickDir = () =>
    run(async () => {
      const dir = await window.glassElectron?.pickFolder?.();
      if (!dir) return;
      await api.updateMobileSettings({ receive_dir: dir });
      await load();
    });

  const openDir = () =>
    run(async () => {
      const { path } = await api.mobileOpenReceiveDir();
      await window.glassElectron?.openPath?.(path);
    });

  const transfers = displayOrder(info?.transfers || []);
  const left = transfers.filter((t) => ACTIVE.includes(t.state)).length;

  return (
    <div
      className="s-card"
      data-testid="mobile-files"
      onDragOver={(e) => {
        e.preventDefault();
        setOver(connected);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (connected) sendFiles(e.dataTransfer.files);
      }}
      style={over ? { borderColor: '#FBBC94' } : undefined}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
        <ImageIcon size={14} color="#FBBC94" /> Chuyển ảnh, video
      </div>
      <div style={hintStyle}>
        {connected
          ? 'Chọn hoặc kéo thả ảnh, video vào đây để gửi xuống điện thoại, mỗi lần tối đa 500 tệp. Muốn gửi từ điện thoại lên PC thì mở tab Kết nối PC trong app điện thoại.'
          : 'Kết nối điện thoại trước để gửi và nhận ảnh, video.'}
      </div>
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT}
          style={{ display: 'none' }}
          onChange={(e) => {
            sendFiles(e.target.files);
            e.target.value = '';
          }}
        />
        <button className="mini-btn peach" disabled={!connected} onClick={() => inputRef.current?.click()}>
          <Send size={12} /> Gửi ảnh, video xuống điện thoại
        </button>
        {clients.length > 1 && (
          <select className="s-select" value={deviceId} onChange={(e) => setTarget(e.target.value)}>
            {clients.map((c) => (
              <option key={c.id} value={c.id}>
                {c.device_name}
              </option>
            ))}
          </select>
        )}
      </div>

      {info && (
        <>
          <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 13 }}>
            <span>Nhận ảnh, video từ điện thoại</span>
            <input
              type="checkbox"
              checked={info.receive_files}
              onChange={(e) => {
                const on = e.target.checked;
                run(async () => {
                  await api.updateMobileSettings({ receive_files: on });
                  await load();
                });
              }}
            />
          </label>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <div style={{ ...hintStyle, ...ellipsis, flex: 1 }} title={info.receive_dir}>
              Lưu vào: {info.receive_dir}
            </div>
            <button className="mini-btn" onClick={openDir}>
              <FolderOpen size={12} /> Mở
            </button>
            <button className="mini-btn" onClick={pickDir}>
              Đổi
            </button>
          </div>
        </>
      )}

      {err && <div style={{ fontSize: 12, color: 'var(--p-fb7185, #fb7185)' }}>{err}</div>}

      {left > 1 && (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 12.5 }}>
          <span>Còn {left} tệp đang chuyển</span>
          <button
            className="mini-btn"
            onClick={() =>
              run(async () => {
                await api.mobileCancelAllFiles();
                await load();
              })
            }
          >
            Hủy tất cả
          </button>
        </div>
      )}

      {transfers.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, maxHeight: 300, overflowY: 'auto' }}>
          {transfers.map((t) => {
            const Arrow = t.direction === 'in' ? ArrowDownLeft : ArrowUpRight;
            const active = ACTIVE.includes(t.state);
            return (
              <div key={t.id} data-state={t.state} style={{ display: 'flex', alignItems: 'center', gap: 9 }}>
                <Thumb t={t} />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: 12.5 }}>
                    <Arrow size={12} style={{ flexShrink: 0 }} />
                    <span style={ellipsis} title={t.name}>
                      {t.name}
                    </span>
                  </div>
                  <div style={{ ...hintStyle, ...(t.state === 'error' ? { color: 'var(--p-fb7185, #fb7185)' } : null) }}>{stateText(t)}</div>
                  {t.state === 'running' && t.size > 0 && (
                    <div style={{ height: 3, borderRadius: 2, background: 'rgb(var(--ink, 255 255 255) / .16)', marginTop: 3 }}>
                      <div style={{ height: '100%', borderRadius: 2, background: '#FBBC94', width: `${Math.min(100, (t.done / t.size) * 100)}%` }} />
                    </div>
                  )}
                </div>
                {active && (
                  <button
                    className="mini-btn"
                    aria-label={`Hủy ${t.name}`}
                    onClick={() =>
                      run(async () => {
                        await api.mobileCancelFile(t.id);
                        await load();
                      })
                    }
                  >
                    <X size={12} />
                  </button>
                )}
                {t.state === 'done' && t.direction === 'in' && t.path && (
                  <button className="mini-btn" onClick={() => run(() => window.glassElectron?.openPath?.(t.path))}>
                    Xem
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
      {transfers.some((t) => !ACTIVE.includes(t.state)) && (
        <div>
          <button className="mini-btn" title="Chỉ xóa khỏi danh sách, tệp vẫn còn trên máy" onClick={() => run(async () => setInfo(await api.mobileClearFiles()))}>
            Xóa danh sách đã xong
          </button>
        </div>
      )}
    </div>
  );
}
