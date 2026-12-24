import React, { useEffect, useRef, useState } from 'react';
import { Smartphone, RefreshCw, Copy, Send, Clipboard, KeyRound, Camera, BookOpen } from 'lucide-react';
import { api } from '../services/api';
import MobileFilesCard from './MobileFilesCard';
import LanDoctorCard from './LanDoctorCard';
import LanCanvas from '../lumi/LanCanvas';

const rowStyle = { display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: 13 };
const hintStyle = { fontSize: 11.5, color: 'rgb(var(--ink, 255 255 255) / .74)', lineHeight: 1.45 };

function timeAgo(ts) {
  if (!ts) return '';
  const sec = Math.max(0, Math.round(Date.now() / 1000 - ts));
  if (sec < 60) return `${sec} giây trước`;
  if (sec < 3600) return `${Math.round(sec / 60)} phút trước`;
  return `${Math.round(sec / 3600)} giờ trước`;
}

const STATE_TEXT = {
  queued: 'Đang xếp hàng',
  running: 'Đang chạy',
  approval: 'Chờ duyệt trên máy',
  done: 'Đã xong',
  error: 'Lỗi',
  rejected: 'Không nhận lệnh',
};

function DeviceSelect({ clients, value, onChange, all }) {
  if (clients.length < 2) return null;
  return (
    <select className="s-select" aria-label="Chọn máy nhận" value={value} onChange={(e) => onChange(e.target.value)}>
      {all && <option value="">Tất cả máy</option>}
      {clients.map((c) => (
        <option key={c.id} value={c.id}>
          {c.device_name}
        </option>
      ))}
    </select>
  );
}

export default function MobileBridgeCard({ playbooks = [], onConfigChange, lightInk }) {
  const [st, setSt] = useState(null);
  const [err, setErr] = useState('');
  const [msg, setMsg] = useState('');
  const [logs, setLogs] = useState([]);
  const [prompt, setPrompt] = useState('');
  const [clipText, setClipText] = useState('');
  const [camSrc, setCamSrc] = useState('');
  const [pcName, setPcName] = useState('');
  const [keyBusy, setKeyBusy] = useState(false);
  const [keyMsg, setKeyMsg] = useState('');
  const [target, setTarget] = useState(''); // máy nhận lệnh và clipboard, '' = tất cả
  const [keyTarget, setKeyTarget] = useState('');
  const [runs, setRuns] = useState([]);
  const mounted = useRef(true);

  const clients = st?.clients || [];
  const connected = clients.length > 0;
  const sendTo = clients.some((c) => c.id === target) ? target : '';
  const keyFrom = clients.some((c) => c.id === keyTarget) ? keyTarget : clients.find((c) => c.secure)?.id || clients[0]?.id || '';

  async function load() {
    try {
      const res = await api.mobileStatus();
      if (!mounted.current) return;
      setSt(res);
      setPcName((prev) => prev || res.settings?.pc_name || '');
      setErr('');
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
      let line = '';
      if (evt.type === 'mobile_log') line = evt.message;
      else if (evt.type === 'mobile_clipboard') line = `Clipboard từ ${evt.device}: ${String(evt.text || '').slice(0, 60)}`;
      else if (evt.type === 'mobile_voice')
        line = `Giọng nói từ ${evt.device}: “${evt.transcript}”${evt.started?.ok ? ' → đã chạy Agent' : evt.started?.reason ? ` (${evt.started.reason})` : ''}`;
      else if (evt.type === 'mobile_keys' && evt.direction === 'pc_to_phone')
        line = `${evt.device} đã lấy ${evt.result?.sent ?? 0} API key từ PC (điện thoại tự bỏ qua key trùng)`;
      else if (evt.type === 'mobile_skill') line = `Nhận Kĩ Năng từ ${evt.device}: ${evt.skill?.name || ''}`;
      else if (evt.type === 'mobile_camera_frame') {
        api.mobileCameraLatest().then((r) => {
          if (mounted.current && r?.frame?.jpegBase64) setCamSrc(`data:image/jpeg;base64,${r.frame.jpegBase64}`);
        }).catch(() => {});
      }
      if (evt.type === 'mobile_status') load();
      if (evt.type === 'mobile_cmd_status' && STATE_TEXT[evt.state]) {
        const id = `${evt.device_id}:${evt.cmd_id}`;
        setRuns((prev) => [{ id, device: evt.device, state: evt.state, message: evt.message }, ...prev.filter((x) => x.id !== id)].slice(0, 5));
      }
      if (line) setLogs((prev) => [{ t: Date.now(), line }, ...prev].slice(0, 30));
    }
    window.addEventListener('glass-mobile', onMobile);
    return () => {
      mounted.current = false;
      clearInterval(timer);
      window.removeEventListener('glass-mobile', onMobile);
    };
  }, []);

  async function patch(p) {
    try {
      setSt(await api.updateMobileSettings(p));
      setErr('');
    } catch (e) {
      setErr(e.message);
    }
  }

  async function newPin() {
    try {
      const pin = await api.mobileNewPin();
      setSt((prev) => ({ ...prev, pin }));
      setErr('');
    } catch (e) {
      setErr(e.message);
    }
  }

  async function regenerate() {
    try {
      setSt(await api.regenerateMobileToken());
      setMsg('Đã tạo mã ghép nối mới. Điện thoại cũ phải quét lại mã QR.');
    } catch (e) {
      setErr(e.message);
    }
  }

  async function send(type, payload, okText) {
    try {
      const res = await api.mobileSend(type, payload, sendTo || null);
      setMsg(res.ok ? okText : 'Không gửi được tới điện thoại.');
      setErr('');
    } catch (e) {
      setErr(e.message);
    }
  }

  async function pushPlaybooks() {
    try {
      const res = await api.mobilePushPlaybooks();
      setMsg(`Đã cập nhật ${res.playbooks} quy trình PC trên điện thoại${res.skills ? `, gửi trả ${res.skills} Kĩ Năng điện thoại` : ''}.`);
      setErr('');
    } catch (e) {
      setErr(e.message);
    }
  }

  async function syncKeys() {
    setKeyBusy(true);
    setKeyMsg('Đang lấy API key từ điện thoại...');
    try {
      const res = await api.mobileSyncKeys(keyFrom || null);
      if (!res.ok) {
        setKeyMsg(res.error || 'Không đồng bộ được.');
      } else {
        const parts = [`Đã thêm ${res.added} key mới`, `bỏ qua ${res.skipped} key trùng`];
        if (res.unsupported?.length) parts.push(`PC chưa hỗ trợ: ${res.unsupported.join(', ')}`);
        setKeyMsg(`${parts.join(', ')}. Key đã có giữ nguyên.`);
        if (res.config && onConfigChange) onConfigChange(res.config);
      }
    } catch (e) {
      setKeyMsg(e.message);
    } finally {
      setKeyBusy(false);
    }
  }

  function copyJson() {
    if (!st?.qr_json) return;
    navigator.clipboard?.writeText(st.qr_json).then(
      () => setMsg('Đã copy mã ghép nối. Dán vào ô "Dán mã QR" trong app điện thoại nếu không quét được.'),
      () => setErr('Không copy được.')
    );
  }

  if (!st) {
    return (
      <div className="s-card">
        <div style={hintStyle}>{err ? `Lỗi: ${err}` : 'Đang tải trạng thái cầu nối điện thoại...'}</div>
      </div>
    );
  }

  const settings = st.settings || {};

  return (
    <>
      {connected && (
        <div className="s-card" data-testid="lan-scene">
          <div className="lan-scene">
            <LanCanvas names={['PC này', ...clients.map((c) => c.device_name)]} latency={clients.length === 1 ? clients[0].latency_ms : null} light={lightInk} width={420} />
          </div>
        </div>
      )}
      {st.running && <LanDoctorCard port={st.port} clients={clients} lightInk={lightInk} />}
      <div className="s-card">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
            <Smartphone size={14} color="#FBBC94" /> Ghép nối GlassAgent trên điện thoại
          </div>
          <span className={`agent-tag ${st.running ? 'vision' : ''}`}>
            {st.running ? `Đang mở cổng ${st.port}` : 'Đang tắt'}
          </span>
        </div>

        <label style={rowStyle}>
          <span>Bật cầu nối điện thoại qua Wi-Fi (LAN)</span>
          <input type="checkbox" checked={Boolean(settings.enabled)} onChange={(e) => patch({ enabled: e.target.checked })} />
        </label>

        {st.tls_error && <div style={{ fontSize: 12, color: 'var(--p-fb7185, #fb7185)' }}>{st.tls_error}. API key sẽ không đồng bộ được.</div>}
        {st.error && <div style={{ fontSize: 12, color: 'var(--p-fb7185, #fb7185)' }}>{st.error}</div>}

        {st.running && st.host && (
          <div style={{ display: 'flex', gap: 14, alignItems: 'flex-start', flexWrap: 'wrap' }}>
            {st.qr_svg ? (
              <div
                style={{ width: 188, height: 188, background: '#fff', borderRadius: 12, padding: 6, flexShrink: 0 }}
                dangerouslySetInnerHTML={{ __html: st.qr_svg }}
              />
            ) : (
              <div style={{ ...hintStyle, width: 188 }}>
                Chưa tạo được ảnh QR (thiếu thư viện qrcode). Bấm "Copy mã ghép nối" rồi dán vào app điện thoại.
              </div>
            )}
            <div style={{ display: 'flex', flexDirection: 'column', gap: 7, flex: 1, minWidth: 200 }}>
              <div style={hintStyle}>
                Trên điện thoại: mở GlassAgent → Cài đặt → Kết nối PC → <b>Quét mã QR</b>. Điện thoại và máy tính phải dùng
                chung một mạng Wi-Fi.
              </div>
              <div style={{ fontSize: 12 }}>
                Địa chỉ: <b>{st.host}:{st.port}</b> · Tên PC: <b>{st.pc_name}</b>
              </div>
              {st.hosts?.length > 1 && (
                <select className="s-select" value={st.host} onChange={(e) => patch({ host: e.target.value })}>
                  {st.hosts.map((h) => (
                    <option key={h} value={h}>
                      {h}
                    </option>
                  ))}
                </select>
              )}
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                <button className="mini-btn" onClick={copyJson}>
                  <Copy size={12} /> Copy mã ghép nối
                </button>
                <button className="mini-btn danger" onClick={regenerate} title="Điện thoại đã ghép sẽ bị ngắt">
                  <KeyRound size={12} /> Đổi mã
                </button>
              </div>
              <div style={hintStyle}>
                Lần đầu bật, Windows có thể hỏi quyền tường lửa cho GlassAgent: chọn <b>Cho phép trên mạng riêng (Private)</b>.
              </div>
            </div>
          </div>
        )}
        {st.running && st.host && st.tls_port !== null && (
          <div className="pin-row" data-testid="pin-row">
            {st.pin ? (
              <>
                <div>
                  <span style={hintStyle}>Trên điện thoại, mở Kết nối PC, chọn <b>Nhập địa chỉ</b> rồi gõ:</span>
                  <div className="pin-values"><b>{st.host}:{st.port}</b><b data-testid="pin-code">{st.pin.code.slice(0, 3)}-{st.pin.code.slice(3)}</b></div>
                </div>
                <span style={hintStyle}>Mã dùng một lần, hết hạn lúc {new Date(st.pin.expires_at * 1000).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' })}.</span>
              </>
            ) : (
              <>
                <span style={hintStyle}>Camera không quét được mã QR?</span>
                <button className="mini-btn" onClick={newPin}><KeyRound size={12} /> Tạo mã PIN để nhập tay</button>
              </>
            )}
          </div>
        )}
        {st.running && !st.host && (
          <div style={{ fontSize: 12, color: 'var(--p-fb7185, #fb7185)' }}>Không tìm thấy địa chỉ mạng LAN. Hãy kết nối máy tính vào Wi-Fi.</div>
        )}

        <div className="grid-2">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <span style={{ fontSize: 12 }}>Tên PC hiện trên điện thoại</span>
            <input
              className="s-input"
              value={pcName}
              placeholder={st.pc_name}
              onChange={(e) => setPcName(e.target.value)}
              onBlur={() => pcName !== (settings.pc_name || '') && patch({ pc_name: pcName })}
            />
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <span style={{ fontSize: 12 }}>Cổng</span>
            <input
              className="s-input"
              type="number"
              defaultValue={settings.port}
              onBlur={(e) => {
                const v = parseInt(e.target.value, 10);
                if (v && v !== settings.port) patch({ port: v });
              }}
            />
          </div>
        </div>

        <label style={rowStyle}>
          <span>Đồng bộ clipboard hai chiều</span>
          <input type="checkbox" checked={Boolean(settings.sync_clipboard)} onChange={(e) => patch({ sync_clipboard: e.target.checked })} />
        </label>
        <label style={rowStyle}>
          <span>
            Cho phép lệnh giọng nói từ điện thoại chạy Agent trên PC
            <span style={{ display: 'block', ...hintStyle, marginTop: 2 }}>Agent vẫn hỏi duyệt theo chế độ an toàn đang chọn.</span>
          </span>
          <input
            type="checkbox"
            checked={Boolean(settings.accept_voice_agent)}
            onChange={(e) => patch({ accept_voice_agent: e.target.checked })}
          />
        </label>
        <label style={rowStyle}>
          <span>
            Cho các điện thoại nối chéo với nhau qua PC này
            <span style={{ display: 'block', ...hintStyle, marginTop: 2 }}>
              iPhone và Android ra lệnh, gửi ảnh, video, clipboard, API key cho nhau khi PC đang mở.
            </span>
          </span>
          <input type="checkbox" checked={Boolean(settings.allow_relay)} onChange={(e) => patch({ allow_relay: e.target.checked })} />
        </label>
        <label style={rowStyle}>
          <span>
            Hiện thông báo của điện thoại Android trên PC này
            <span style={{ display: 'block', ...hintStyle, marginTop: 2 }}>
              Trên điện thoại bạn nói "đưa thông báo lên máy tính" để cấp quyền. Tin có mã xác minh không được gửi.
            </span>
          </span>
          <input type="checkbox" checked={Boolean(settings.phone_notices)} onChange={(e) => patch({ phone_notices: e.target.checked })} />
        </label>
        {err && <div style={{ fontSize: 12, color: 'var(--p-fb7185, #fb7185)' }}>{err}</div>}
        {msg && <div style={{ fontSize: 12, color: 'var(--p-7dd3fc, #7dd3fc)' }}>{msg}</div>}
      </div>

      <div className="s-card">
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
          <div style={{ fontWeight: 600, fontSize: 13 }}>Điện thoại đang kết nối ({clients.length})</div>
          <button className="mini-btn" onClick={load}>
            <RefreshCw size={12} /> Làm mới
          </button>
        </div>
        {!connected && <div style={hintStyle}>Chưa có điện thoại nào. Quét mã QR ở trên bằng app GlassAgent trên điện thoại, nhiều máy cùng quét được.</div>}
        {clients.map((c) => (
          <div key={c.id} style={{ fontSize: 12.5, display: 'flex', justifyContent: 'space-between', gap: 8 }}>
            <span>
              <b>{c.device_name}</b> · {c.platform === 'ios' ? 'iOS' : 'Android'} {c.android_version} · {c.remote}
              <span style={{ display: 'block', ...hintStyle }}>
                {c.proto < 2
                  ? 'App bản cũ: hãy cập nhật để nối chéo và đồng bộ API key'
                  : c.secure
                    ? 'Kết nối mã hóa'
                    : 'Chưa mã hóa, không gửi API key'}
              </span>
            </span>
            <span style={{ color: 'rgb(var(--ink, 255 255 255) / .74)' }}>
              {c.latency_ms ? `${c.latency_ms} ms · ` : ''}
              {timeAgo(c.last_seen)}
            </span>
          </div>
        ))}
      </div>

      <MobileFilesCard clients={clients} />

      {connected && (
        <div className="s-card">
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
            <div style={{ fontWeight: 600, fontSize: 13 }}>Gửi xuống điện thoại</div>
            <DeviceSelect clients={clients} value={sendTo} onChange={setTarget} all />
          </div>
          <textarea
            className="s-input"
            rows={2}
            placeholder="Lệnh cho Agent trên điện thoại, ví dụ: mở YouTube và tìm nhạc lofi"
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
          />
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <button
              className="mini-btn peach"
              disabled={!prompt.trim()}
              onClick={() => send('agent_dispatch', { prompt: prompt.trim() }, 'Đã gửi lệnh Agent xuống điện thoại.')}
            >
              <Send size={12} /> Chạy Agent trên điện thoại
            </button>
            <button className="mini-btn" onClick={pushPlaybooks} disabled={playbooks.length === 0}>
              <BookOpen size={12} /> Cập nhật danh sách quy trình trên điện thoại
            </button>
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <input
              className="s-input"
              style={{ flex: 1 }}
              placeholder="Chữ gửi vào clipboard điện thoại"
              value={clipText}
              onChange={(e) => setClipText(e.target.value)}
            />
            <button
              className="mini-btn"
              disabled={!clipText}
              onClick={() =>
                send('clipboard_sync', { text: clipText, timestamp: Date.now(), source: 'pc' }, 'Đã gửi clipboard xuống điện thoại.')
              }
            >
              <Clipboard size={12} /> Gửi
            </button>
          </div>
          {runs.map((x) => (
            <div key={x.id} data-testid="mobile-run" style={{ ...hintStyle, ...(['error', 'rejected'].includes(x.state) ? { color: 'var(--p-fb7185, #fb7185)' } : null) }}>
              <b>{x.device}</b> · {STATE_TEXT[x.state]}
              {x.message ? `: ${x.message.slice(0, 300)}` : ''}
            </div>
          ))}
        </div>
      )}

      {connected && (
        <div className="s-card">
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
            <KeyRound size={14} /> Đồng bộ API key
          </div>
          <div style={hintStyle}>
            Lấy API key của điện thoại về PC: chỉ thêm key PC chưa có, key trùng bỏ qua, key đã có giữ nguyên. Muốn điện thoại lấy key
            của PC thì bấm “Lấy key từ PC” trong tab Kết nối PC của app điện thoại.
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <button className="mini-btn peach" onClick={syncKeys} disabled={keyBusy}>
              <RefreshCw size={12} /> {keyBusy ? 'Đang đồng bộ...' : 'Lấy key từ điện thoại'}
            </button>
            <DeviceSelect clients={clients} value={keyFrom} onChange={setKeyTarget} />
          </div>
          {keyMsg && <div style={{ fontSize: 12, color: 'var(--p-7dd3fc, #7dd3fc)' }}>{keyMsg}</div>}
        </div>
      )}

      {camSrc && (
        <div className="s-card">
          <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontWeight: 600, fontSize: 13 }}>
            <Camera size={14} /> Camera điện thoại
          </div>
          <img src={camSrc} alt="Camera điện thoại" style={{ maxWidth: '100%', borderRadius: 10 }} />
        </div>
      )}

      {logs.length > 0 && (
        <div className="s-card">
          <div style={{ fontWeight: 600, fontSize: 13 }}>Nhật ký cầu nối</div>
          {logs.map((l) => (
            <div key={l.t + l.line} style={hintStyle}>
              {new Date(l.t).toLocaleTimeString('vi-VN')} · {l.line}
            </div>
          ))}
        </div>
      )}
    </>
  );
}
