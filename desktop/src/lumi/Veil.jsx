import React, { useEffect, useRef, useState } from 'react';
import { api } from '../services/api';
import Lumi from './Lumi';

/** Phím nhanh che và hiện cửa sổ, chỉ có tác dụng khi GlassAgent đang ở trước. */
export const isVeilKey = (e) => e.ctrlKey && e.shiftKey && !e.altKey && e.code === 'KeyH';

function Cover({ light, title, sub, children, ...rest }) {
  const box = useRef(null);
  useEffect(() => {
    const back = document.activeElement;
    box.current.focus();
    return () => back?.focus?.();
  }, []);
  return (
    <div ref={box} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title} className={`lumi-veil no-drag ${light ? 'light' : 'dark'}`} {...rest}>
      <Lumi size={120} mood="sleep" light={light} symbols={false} />
      <h2>{title}</h2>
      <p aria-live="polite">{sub}</p>
      {children}
    </div>
  );
}

/** Màn che nhanh khi có người đứng cạnh. Bấm vào đâu cũng hiện lại. */
export function Veil({ light, onClose }) {
  return <Cover light={light} title="Đang che màn hình" sub="Bấm vào đây hoặc Ctrl+Shift+H để hiện lại." onClick={onClose} data-testid="lumi-veil" />;
}

/** Màn khóa lúc mở app: chỉ hiện nội dung khi Windows Hello xác nhận đúng chủ máy. */
export function AppLock({ light, onOpen }) {
  const [said, setSaid] = useState('Xác nhận bằng Windows Hello để tiếp tục.');
  const [asking, setAsking] = useState(false);

  async function unlock() {
    setAsking(true);
    try {
      const { ok } = await api.unlockApp();
      if (ok) { onOpen(); return; }
      setSaid('Windows Hello chưa xác nhận được bạn. Bạn thử lại nhé.');
    } catch (err) {
      setSaid(err.message);
    }
    setAsking(false);
  }
  useEffect(() => { unlock(); }, []);

  return (
    <Cover light={light} title="GlassAgent đang khóa" sub={said} data-testid="lumi-lock">
      <button type="button" onClick={unlock} disabled={asking}>{asking ? 'Đang chờ Windows Hello…' : 'Mở khóa'}</button>
    </Cover>
  );
}
