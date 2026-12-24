import React, { useEffect, useRef, useState } from 'react';
import { ArrowDownLeft, ArrowUpRight, Film, Image as ImageIcon, X } from 'lucide-react';
import { api, buildMediaUrl } from '../../services/api';
import { Group, More, Small, Toggle } from './parts';

const ACCEPT = 'image/*,video/*,.heic,.heif,.dng,.mkv,.mts,.flv';
const ACTIVE = ['sent', 'waiting', 'running', 'saving'];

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
function doneText(t) {
  if (t.direction !== 'in') return t.from_name ? `Đã chuyển từ ${t.from_name} sang ${t.device}` : `Đã gửi tới ${t.device}`;
  return t.path ? `Đã nhận từ ${t.device}` : `${t.device} gửi cho ${(t.relay_to || []).join(', ')}`;
}

function stateText(t) {
  switch (t.state) {
    case 'running': return `${fmtSize(t.done)} / ${t.size ? fmtSize(t.size) : '?'}`;
    case 'saving': return 'Điện thoại đang lưu...';
    case 'done': return doneText(t);
    case 'error': return t.error || 'Lỗi';
    case 'canceled': return 'Đã hủy';
    default: return 'Đang chờ điện thoại...';
  }
}

function Thumb({ t }) {
  const [failed, setFailed] = useState(false);
  const canShow = t.kind === 'image' && !failed && (t.direction === 'out' || t.state === 'done');
  const Icon = t.kind === 'video' ? Film : ImageIcon;
  return (
    <span className="set-thumb">
      {canShow ? <img src={buildMediaUrl(`/api/mobile/files/thumb/${t.id}`)} alt="" loading="lazy" onError={() => setFailed(true)} /> : <Icon size={17} />}
    </span>
  );
}

function Transfer({ t, onCancel, onView }) {
  const inbound = t.direction === 'in';
  const Arrow = inbound ? ArrowDownLeft : ArrowUpRight;
  return (
    <div className="set-row" data-state={t.state}>
      <Thumb t={t} />
      <span className="set-name">
        <span className="cut" title={t.name}><Arrow size={12} /> {t.name}</span>
        <small className={t.state === 'error' ? 'bad' : undefined}>{stateText(t)}</small>
        {t.state === 'running' && t.size > 0 && <progress max={t.size} value={t.done} />}
      </span>
      {ACTIVE.includes(t.state) && <button type="button" className="set-icon" aria-label={`Hủy ${t.name}`} title="Hủy" onClick={onCancel}><X size={15} /></button>}
      {t.state === 'done' && inbound && t.path && <Small onClick={onView}>Xem</Small>}
    </div>
  );
}

/** Gửi ảnh, video xuống điện thoại và xem tệp điện thoại gửi lên (đi qua Wi-Fi, không qua Internet). */
export default function MobileFiles({ clients, attempt, say }) {
  const [info, setInfo] = useState(null);
  const [target, setTarget] = useState('');
  const [over, setOver] = useState(false);
  const picker = useRef(null);
  const alive = useRef(true);
  const deviceId = clients.some((c) => c.id === target) ? target : clients[0].id;

  const load = async () => {
    const res = await api.mobileFiles().catch(() => null);
    if (alive.current && res) setInfo(res);
  };
  const run = (job) => attempt(async () => { await job(); await load(); });

  useEffect(() => {
    alive.current = true;
    load();
    const timer = setInterval(load, 5000);
    const onMobile = (e) => {
      const { type, transfer } = e.detail || {};
      if (type !== 'mobile_file') return;
      setInfo((prev) => prev && ({
        ...prev,
        transfers: prev.transfers.some((t) => t.id === transfer.id) ? prev.transfers.map((t) => (t.id === transfer.id ? transfer : t)) : [transfer, ...prev.transfers],
      }));
    };
    window.addEventListener('glass-mobile', onMobile);
    return () => { alive.current = false; clearInterval(timer); window.removeEventListener('glass-mobile', onMobile); };
  }, []);

  function sendFiles(files) {
    const paths = [...(files || [])].map((f) => window.glassElectron?.getPathForFile?.(f) || '').filter(Boolean);
    if (!paths.length) return;
    run(async () => {
      const res = await api.mobileSendFiles(paths, deviceId);
      if (res.rejected.length) say(res.rejected.slice(0, 3).map((r) => `${r.name}: ${r.reason}`).join(' · '));
    });
  }
  const pickDir = () => run(async () => {
    const dir = await window.glassElectron?.pickFolder?.();
    if (dir) await api.updateMobileSettings({ receive_dir: dir });
  });
  const openDir = () => run(async () => {
    const { path } = await api.mobileOpenReceiveDir();
    await window.glassElectron?.openPath?.(path);
  });

  const transfers = displayOrder(info?.transfers || []);
  const left = transfers.filter((t) => ACTIVE.includes(t.state)).length;
  return (
    <Group
      title="Ảnh và video" data-testid="mobile-files" className={`set-group${over ? ' drop' : ''}`}
      side={(
        <More
          label="Tùy chọn ảnh và video" head={info?.receive_dir}
          items={[
            ['Mở thư mục nhận', openDir], ['Đổi thư mục nhận', pickDir],
            left > 1 && ['Hủy tất cả', () => run(api.mobileCancelAllFiles), true],
            transfers.length > left && ['Xóa danh sách đã xong', () => attempt(async () => setInfo(await api.mobileClearFiles()))],
          ]}
        />
      )}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); e.stopPropagation(); setOver(false); sendFiles(e.dataTransfer.files); }}
    >
      <input ref={picker} type="file" multiple hidden accept={ACCEPT} onChange={(e) => { sendFiles(e.target.files); e.target.value = ''; }} />
      <div className="set-line">
        {clients.length > 1 && <select className="grow" aria-label="Máy nhận ảnh" value={deviceId} onChange={(e) => setTarget(e.target.value)}>{clients.map((c) => <option key={c.id} value={c.id}>{c.device_name}</option>)}</select>}
        <Small onClick={() => picker.current.click()}>Chọn ảnh, video để gửi</Small>
      </div>
      {info && <Toggle name="Nhận ảnh, video từ điện thoại" checked={info.receive_files} onChange={(receive_files) => run(() => api.updateMobileSettings({ receive_files }))} />}
      <div className="set-files">
        {transfers.map((t) => <Transfer key={t.id} t={t} onCancel={() => run(() => api.mobileCancelFile(t.id))} onView={() => attempt(() => window.glassElectron?.openPath?.(t.path))} />)}
      </div>
    </Group>
  );
}
