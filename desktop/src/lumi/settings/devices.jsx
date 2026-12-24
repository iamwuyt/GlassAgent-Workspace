import React, { useEffect, useRef, useState } from 'react';
import { api } from '../../services/api';
import LanCanvas from '../LanCanvas';
import Lumi from '../Lumi';
import LanDoctor from './LanDoctor';
import MobileFiles from './MobileFiles';
import { Empty, Field, Fold, Group, Main, Page, Row, Small, Toggle } from './parts';

const RUN_STATE = {
  queued: ['wait', 'Đang xếp hàng'],
  running: ['wait', 'Đang chạy'],
  approval: ['wait', 'Chờ duyệt trên máy đó'],
  done: ['ok', 'Đã xong'],
  error: ['bad', 'Lỗi'],
  rejected: ['bad', 'Máy đó không nhận lệnh'],
};

function DeviceSelect({ clients, value, onChange, all }) {
  if (clients.length < 2) return null;
  return (
    <select aria-label="Chọn máy nhận" value={value} onChange={(e) => onChange(e.target.value)}>
      {all && <option value="">Tất cả máy</option>}
      {clients.map((c) => <option key={c.id} value={c.id}>{c.device_name}</option>)}
    </select>
  );
}

/** Một dòng nhật ký cho sự kiện từ điện thoại; rỗng thì không ghi. */
function eventLine(evt) {
  switch (evt.type) {
    case 'mobile_log': return evt.message;
    case 'mobile_clipboard': return `Clipboard từ ${evt.device}: ${String(evt.text || '').slice(0, 60)}`;
    case 'mobile_voice': return `Giọng nói từ ${evt.device}: “${evt.transcript}”${evt.started?.ok ? ', đã chạy Agent' : evt.started?.reason ? ` (${evt.started.reason})` : ''}`;
    case 'mobile_keys': return evt.direction === 'pc_to_phone' ? `${evt.device} đã lấy ${evt.result?.sent ?? 0} API Key từ PC` : '';
    case 'mobile_skill': return `Nhận Kĩ Năng từ ${evt.device}: ${evt.skill?.name || ''}`;
    default: return '';
  }
}

/** Mã QR để nối thêm máy, kèm mã PIN khi camera không quét được. */
function Pairing({ st, onPin, onCopy, onHost }) {
  if (!st.host) return <Empty>PC chưa vào mạng Wi-Fi nào.</Empty>;
  return (
    <div className="set-pair">
      {st.qr_svg && <div className="set-qr" dangerouslySetInnerHTML={{ __html: st.qr_svg }} />}
      <p>Mở GlassAgent trên điện thoại, vào Cài đặt, Thiết bị rồi quét mã.</p>
      {st.tls_port !== null && st.pin && (
        <div data-testid="pin-row">
          <div className="set-pin"><b>{st.host}:{st.port}</b><b data-testid="pin-code">{st.pin.code.slice(0, 3)}-{st.pin.code.slice(3)}</b></div>
          <p>Mã PIN dùng một lần, hết hạn lúc {new Date(st.pin.expires_at * 1000).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}.</p>
        </div>
      )}
      <div className="set-line center">
        {st.tls_port !== null && !st.pin && <Small onClick={onPin}>Tạo mã PIN</Small>}
        <Small onClick={onCopy}>Copy mã</Small>
        {st.hosts?.length > 1 && <select aria-label="Địa chỉ của PC" value={st.host} onChange={(e) => onHost(e.target.value)}>{st.hosts.map((h) => <option key={h}>{h}</option>)}</select>}
      </div>
    </div>
  );
}

export default function DevicesPage({ title, setConfig, attempt, say, light }) {
  const [st, setSt] = useState(null);
  const [adding, setAdding] = useState(false);
  const [logs, setLogs] = useState([]);
  const [prompt, setPrompt] = useState('');
  const [clip, setClip] = useState('');
  const [camSrc, setCamSrc] = useState('');
  const [target, setTarget] = useState(''); // máy nhận lệnh và clipboard, '' = tất cả
  const [keyTarget, setKeyTarget] = useState('');
  const [busyKeys, setBusyKeys] = useState(false);
  const [runs, setRuns] = useState([]);
  const alive = useRef(true);

  const clients = st?.clients || [];
  const connected = clients.length > 0;
  const sendTo = clients.some((c) => c.id === target) ? target : '';
  const keyFrom = clients.some((c) => c.id === keyTarget) ? keyTarget : clients.find((c) => c.secure)?.id || clients[0]?.id || '';

  const load = async () => {
    const res = await api.mobileStatus().catch(() => null); // lần sau gọi lại, không cần báo
    if (alive.current && res) setSt(res);
  };

  useEffect(() => {
    alive.current = true;
    load();
    const timer = setInterval(load, 5000);
    const onMobile = (e) => {
      const evt = e.detail || {};
      if (evt.type === 'mobile_status') load();
      if (evt.type === 'mobile_camera_frame') {
        api.mobileCameraLatest().then((r) => { if (alive.current && r?.frame?.jpegBase64) setCamSrc(`data:image/jpeg;base64,${r.frame.jpegBase64}`); }).catch(() => {});
      }
      if (evt.type === 'mobile_cmd_status' && RUN_STATE[evt.state]) {
        const id = `${evt.device_id}:${evt.cmd_id}`;
        setRuns((prev) => [{ id, device: evt.device, state: evt.state, message: evt.message }, ...prev.filter((x) => x.id !== id)].slice(0, 5));
      }
      const line = eventLine(evt);
      if (line) setLogs((prev) => [{ t: Date.now(), line }, ...prev].slice(0, 30));
    };
    window.addEventListener('glass-mobile', onMobile);
    return () => { alive.current = false; clearInterval(timer); window.removeEventListener('glass-mobile', onMobile); };
  }, []);
  // Nối được máy mới thì cất mã QR đi.
  useEffect(() => { setAdding(false); }, [clients.length]);

  if (!st) return <Page title={title} />;
  const settings = st.settings || {};
  const patch = (p) => attempt(async () => setSt(await api.updateMobileSettings(p)));
  const send = (type, payload, done) => attempt(async () => {
    const res = await api.mobileSend(type, payload, sendTo || null);
    if (res.ok) done?.(); else say('Không gửi được tới điện thoại.');
  });
  const newPin = () => attempt(async () => { const pin = await api.mobileNewPin(); setSt((prev) => ({ ...prev, pin })); });
  const copyCode = () => attempt(async () => { await navigator.clipboard.writeText(st.qr_json); say('Đã copy. Dán vào ô Dán mã trên điện thoại.', true); });
  const regenerate = () => attempt(async () => { setSt(await api.regenerateMobileToken()); say('Đã đổi mã. Các máy cũ phải quét lại.', true); });
  const pushPlaybooks = () => attempt(async () => { const res = await api.mobilePushPlaybooks(); say(`Điện thoại đã có ${res.playbooks} Kĩ Năng của PC.`, true); });
  const syncKeys = async () => {
    setBusyKeys(true);
    await attempt(async () => {
      const res = await api.mobileSyncKeys(keyFrom || null);
      if (!res.ok) { say(res.error || 'Không lấy được key.'); return; }
      if (res.config) setConfig(res.config);
      say(`Đã thêm ${res.added} key mới, bỏ qua ${res.skipped} key trùng.${res.unsupported?.length ? ` PC chưa hỗ trợ ${res.unsupported.join(', ')}.` : ''}`, true);
    });
    setBusyKeys(false);
  };
  const dispatch = () => send('agent_dispatch', { prompt: prompt.trim() }, () => setPrompt(''));

  const pairing = <Pairing st={st} onPin={newPin} onCopy={copyCode} onHost={(host) => patch({ host })} />;
  const problem = st.error || st.tls_error;
  return (
    <Page title={title} action={connected && !adding ? <Main onClick={() => setAdding(true)}>Nối thêm máy</Main> : null}>
      {problem && <p className="set-problem" role="alert">{problem}</p>}
      {st.running && <LanDoctor port={st.port} clients={clients} />}

      {!connected && (
        <div className="set-hello">
          <Lumi size={150} light={light} mood={st.running ? 'curious' : 'sleep'} />
          <p>{st.running ? 'Chưa nối máy nào' : 'Kết nối đang tắt'}</p>
          {!st.running && <Main onClick={() => patch({ enabled: true })}>Bật kết nối</Main>}
        </div>
      )}
      {connected && (
        <>
          <div className="set-scene" data-testid="lan-scene">
            <LanCanvas names={['PC này', ...clients.map((c) => c.device_name)]} latency={clients.length === 1 ? clients[0].latency_ms : null} light={light} width={420} />
          </div>
          <Group>
            {clients.map((c) => (
              <Row
                key={c.id} dot={c.proto < 2 || !c.secure ? 'wait' : 'ok'} name={c.device_name} note={c.platform === 'ios' ? 'iPhone' : 'Android'}
                value={c.proto < 2 ? 'Cần cập nhật app' : c.secure ? (c.latency_ms ? `${c.latency_ms} ms` : 'Đã nối') : 'Chưa mã hóa'}
              />
            ))}
          </Group>
        </>
      )}
      {st.running && (!connected || adding) && pairing}

      {connected && (
        <Group title="Ra lệnh" data-testid="remote-command" side={<DeviceSelect clients={clients} value={sendTo} onChange={setTarget} all />}>
          <div className="set-line">
            <input
              className="grow" aria-label="Việc cần làm" placeholder="Việc cần làm, ví dụ: mở YouTube tìm nhạc lofi" value={prompt} onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing && prompt.trim()) dispatch(); }}
            />
            <Small disabled={!prompt.trim()} onClick={dispatch}>Gửi lệnh</Small>
          </div>
          {runs.map((x) => {
            const [tone, text] = RUN_STATE[x.state];
            return <Row key={x.id} data-testid="mobile-run" dot={tone} name={x.device} sub={x.message?.slice(0, 300)} value={text} />;
          })}
        </Group>
      )}
      {connected && <MobileFiles clients={clients} attempt={attempt} say={say} />}
      {camSrc && <Group title="Camera điện thoại"><img className="set-cam" src={camSrc} alt="Camera điện thoại" /></Group>}

      {connected && (
        <Fold title="Đồng bộ">
          <div className="set-row">
            <span className="set-name">API Key</span>
            <DeviceSelect clients={clients} value={keyFrom} onChange={setKeyTarget} />
            <Small disabled={busyKeys} onClick={syncKeys}>{busyKeys ? 'Đang lấy...' : 'Lấy key từ điện thoại'}</Small>
          </div>
          <div className="set-row"><span className="set-name">Kĩ Năng của PC</span><Small onClick={pushPlaybooks}>Gửi sang điện thoại</Small></div>
          <div className="set-line">
            <input className="grow" aria-label="Chữ gửi vào clipboard điện thoại" placeholder="Chữ gửi vào clipboard điện thoại" value={clip} onChange={(e) => setClip(e.target.value)} />
            <Small disabled={!clip} onClick={() => send('clipboard_sync', { text: clip, timestamp: Date.now(), source: 'pc' }, () => setClip(''))}>Gửi chữ</Small>
          </div>
        </Fold>
      )}
      <Fold title="Tùy chọn kết nối">
        <Toggle name="Cho điện thoại kết nối" checked={Boolean(settings.enabled)} onChange={(enabled) => patch({ enabled })} />
        <Toggle name="Dùng chung clipboard" checked={Boolean(settings.sync_clipboard)} onChange={(sync_clipboard) => patch({ sync_clipboard })} />
        <Toggle name="Nhận lệnh giọng nói từ điện thoại" checked={Boolean(settings.accept_voice_agent)} onChange={(accept_voice_agent) => patch({ accept_voice_agent })} />
        <Toggle name="Cho các điện thoại nối nhau qua PC" checked={Boolean(settings.allow_relay)} onChange={(allow_relay) => patch({ allow_relay })} />
        <Toggle name="Hiện thông báo của điện thoại Android" checked={Boolean(settings.phone_notices)} onChange={(phone_notices) => patch({ phone_notices })} />
        <label className="set-row"><span className="set-name">Tên PC</span><Field value={settings.pc_name || ''} placeholder={st.pc_name} onSave={(pc_name) => patch({ pc_name })} /></label>
        <label className="set-row"><span className="set-name">Cổng</span><Field type="number" className="num" value={settings.port} onSave={(text) => { const port = parseInt(text, 10); return port ? patch({ port }) : null; }} /></label>
        <div className="set-row"><span className="set-name">Mã ghép nối</span><Small danger onClick={regenerate}>Đổi mã</Small></div>
      </Fold>
      {logs.length > 0 && (
        <Fold title="Nhật ký kết nối">
          {logs.map((l) => <Row key={l.t + l.line} name={l.line} value={new Date(l.t).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })} />)}
        </Fold>
      )}
    </Page>
  );
}
