import React, { useEffect, useState } from 'react';
import { api } from '../../services/api';
import { Group, Main, More, Row, Small } from './parts';

/** Báo khi khác dải mạng, hoặc khi Windows đang chặn điện thoại vào cầu nối và mở cổng giúp, chỉ cho mạng Riêng. */
export default function LanDoctor({ port, clients }) {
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
  const check = () => run('check', api.mobileDoctor);

  useEffect(() => {
    setFixed(false);
    check();
  }, [port]);

  if (!state) return null;
  const isPublic = state.network === 'public';
  const blocked = state.firewall === 'blocked';
  const phone = clients[0];
  const again = async () => {
    const next = await check();
    if (next?.subnet?.mismatch) setNote('Chưa thấy điện thoại. Bạn mở GlassAgent trên điện thoại rồi bấm Kết nối nhé.');
  };

  if (state.subnet?.mismatch && !phone && !isPublic && !blocked && !fixed) {
    const { pc_ip: pc, phone_ip: phoneIp, phone_name: name } = state.subnet;
    return (
      <Group title="Hai máy đang ở khác Wi-Fi" data-testid="lan-apart">
        <Row dot="ok" name="PC này" note={state.network_name} value={pc} />
        <Row dot="bad" name={name || 'Điện thoại'} value={phoneIp} />
        <p className="set-tip">{note || 'Tắt 5G trên điện thoại rồi vào cùng Wi-Fi với PC.'}</p>
        <div className="set-line"><Small disabled={Boolean(busy)} onClick={again}>{busy ? 'Đang quét...' : 'Quét lại'}</Small></div>
      </Group>
    );
  }
  if (!state.supported) return null;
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
  const advice = good ? 'Quét lại mã QR bằng điện thoại.'
    : isPublic ? 'Nếu đây là Wi-Fi nhà bạn, hãy đổi sang Mạng riêng (Private).'
      : 'Windows sẽ hỏi quyền quản trị. Cổng chỉ mở trong mạng riêng của bạn.';
  return (
    <Group title={good ? 'Đã mở cổng' : 'Windows đang chặn điện thoại'} data-testid="lan-doctor">
      <Row dot={isPublic ? 'bad' : state.network === 'private' ? 'ok' : 'off'} name="Mạng" note={state.network_name} value={isPublic ? 'Công cộng' : state.network === 'private' ? 'Riêng' : 'Chưa rõ'} />
      <Row dot={blocked ? 'bad' : state.firewall === 'open' ? 'ok' : 'off'} name={`Cổng ${port}`} value={blocked ? 'Đang bị chặn' : state.firewall === 'open' ? 'Đang mở' : 'Chưa rõ'} />
      <p className="set-tip" role="status">{note || advice}</p>
      <div className="set-line">
        {isPublic && <Main onClick={() => window.open('ms-settings:network-status')}>Mở cài đặt mạng</Main>}
        {!isPublic && blocked && <Main disabled={Boolean(busy)} onClick={open}>{busy === 'open' ? 'Đang chờ Windows...' : `Mở cổng ${port}`}</Main>}
        <Small disabled={Boolean(busy)} onClick={check}>{busy === 'check' ? 'Đang kiểm tra...' : 'Kiểm tra lại'}</Small>
        {!isPublic && blocked && <More label="Cách khác" items={[['Sao chép lệnh để tự mở', copy]]} />}
      </div>
    </Group>
  );
}
