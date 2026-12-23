import React, { useEffect, useState } from 'react';
import { ClipboardCopy, RefreshCw, ShieldCheck, Settings } from 'lucide-react';
import { api } from '../services/api';
import Lumi from '../lumi/Lumi';

/**
 * Báo khi Windows đang chặn điện thoại vào cầu nối và mở cổng giúp, chỉ cho mạng Riêng.
 * `lightInk` là null ở giao diện cổ điển, khi đó không vẽ Lumi.
 */
export default function LanDoctorCard({ port, clients, lightInk }) {
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState('');
  const [note, setNote] = useState('');
  const [fixed, setFixed] = useState(false);

  async function run(name, job) {
    setBusy(name);
    setNote('');
    try {
      const next = await job();
      setState(next);
      return next;
    } catch (err) {
      setNote(err.message);
      return null;
    } finally {
      setBusy('');
    }
  }

  useEffect(() => {
    setFixed(false);
    run('check', api.mobileDoctor);
  }, [port]);

  if (!state?.supported) return null;
  const isPublic = state.network === 'public';
  const blocked = state.firewall === 'blocked';
  const phone = clients[0];
  // Đã có điện thoại vào được thì cổng không bị chặn thật, đừng báo động.
  if (!fixed && (phone || (!isPublic && !blocked))) return null;

  const open = async () => {
    const next = await run('open', api.mobileOpenPort);
    if (next?.firewall === 'open') setFixed(true);
    else if (next) setNote('Windows chưa nhận quy tắc mới. Phần mềm diệt virus có tường lửa riêng cũng có thể đang chặn.');
  };
  const copy = () => navigator.clipboard?.writeText(state.commands.join('\n')).then(
    () => setNote('Đã sao chép. Mở PowerShell bằng quyền quản trị (Run as administrator) rồi dán vào.'),
    () => setNote('Không sao chép được.'),
  );

  const good = !isPublic && !blocked;
  const rows = [
    ['Mạng đang để chế độ Riêng (Private)', isPublic ? 'Đang để Công cộng' : state.network === 'private' ? 'Đạt' : 'Chưa rõ', !isPublic],
    [`Windows cho vào cổng ${port}`, blocked ? 'Đang bị chặn' : state.firewall === 'open' ? 'Đạt' : 'Chưa rõ', !blocked],
    ['Điện thoại gọi được tới PC', phone ? `Đạt${phone.latency_ms ? ` · ${phone.latency_ms} ms` : ''}` : good ? 'Chờ điện thoại quét mã' : 'Chờ mở cổng', Boolean(phone)],
  ];

  return (
    <section className="s-card lan-doctor" data-testid="lan-doctor">
      {lightInk !== null && (
        <div className="lan-doctor-face"><Lumi size={96} light={lightInk} mood={good ? 'smile' : 'ask'} /></div>
      )}
      <div className="lan-doctor-main">
        <h3>{good ? 'Cổng đã mở, điện thoại vào được rồi' : isPublic ? 'Windows đang coi mạng này là mạng công cộng' : `Tường lửa Windows đang chặn cổng ${port}`}</h3>
        <p>
          {good ? 'Bạn mở lại mã QR trên PC và quét bằng điện thoại.'
            : isPublic ? `Hãy đổi mạng ${state.network_name ? `“${state.network_name}” ` : ''}sang Mạng riêng (Private) nếu đây là Wi-Fi nhà bạn. GlassAgent không mở cổng trên mạng công cộng.`
              : 'Điện thoại quét được mã QR nhưng tín hiệu không vào được PC. Bấm nút bên dưới để mở cổng, chỉ trong mạng riêng của bạn.'}
        </p>
        <dl>
          {rows.map(([name, value, ok]) => <div key={name}><dt>{name}</dt><dd className={ok ? 'ok' : value.startsWith('Chờ') || value === 'Chưa rõ' ? '' : 'bad'}>{value}</dd></div>)}
        </dl>
        {note && <p className="lan-doctor-note" role="status">{note}</p>}
        <div className="lan-doctor-actions">
          {isPublic && <button type="button" className="mini-btn peach" onClick={() => window.open('ms-settings:network-status')}><Settings size={12} /> Mở cài đặt mạng</button>}
          {!isPublic && blocked && (
            <>
              <button type="button" className="mini-btn peach" disabled={Boolean(busy)} onClick={open}>
                <ShieldCheck size={12} /> {busy === 'open' ? 'Đang chờ Windows hỏi quyền...' : `Tự mở cổng ${port} (quyền quản trị)`}
              </button>
              <button type="button" className="mini-btn" onClick={copy}><ClipboardCopy size={12} /> Sao chép lệnh</button>
            </>
          )}
          <button type="button" className="mini-btn" disabled={Boolean(busy)} onClick={() => run('check', api.mobileDoctor)}>
            <RefreshCw size={12} /> {busy === 'check' ? 'Đang kiểm tra...' : 'Kiểm tra lại'}
          </button>
        </div>
        {!isPublic && blocked && <pre>{state.commands.join('\n')}</pre>}
      </div>
    </section>
  );
}
