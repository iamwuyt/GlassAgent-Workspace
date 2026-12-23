import React, { useEffect, useRef, useState } from 'react';
import { ArrowUp, Square } from 'lucide-react';
import { api } from '../services/api';
import { HOLD_MS, record } from './voice.mjs';

/**
 * Nút gửi của giao diện Lumi: bấm để gửi, giữ để nói.
 * Lời nói được đưa vào ô nhập cho người dùng xem lại, không tự gửi đi.
 */
export default function SendButton({ running, onSend, onText, onState, onError }) {
  const [state, setState] = useState(''); // '' | 'listening' | 'writing'
  const hold = useRef({ timer: 0, spoke: false, pressed: false, session: null });

  const show = (next) => {
    setState(next);
    onState(next);
  };

  async function begin() {
    const h = hold.current;
    h.spoke = true;
    show('listening');
    try {
      const session = await record();
      h.session = session;
      if (!h.pressed) finish(); // đã thả tay trong lúc chờ mở micro
    } catch (err) {
      show('');
      onError(err.message);
    }
  }

  async function finish() {
    const h = hold.current;
    const { session } = h;
    if (!session) return;
    h.session = null;
    show('writing');
    try {
      const wav = await session.stop();
      const text = wav ? (await api.transcribe(wav)).text : '';
      if (text) onText(text);
      else onError('Chưa nghe rõ. Bạn giữ nút, nói xong rồi mới thả nhé.');
    } catch (err) {
      onError(err.message);
    }
    show('');
  }

  const down = (e) => {
    const h = hold.current;
    if (running || state || e.button) return;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    h.pressed = true;
    h.spoke = false;
    h.timer = setTimeout(begin, HOLD_MS);
  };
  const up = () => {
    const h = hold.current;
    h.pressed = false;
    clearTimeout(h.timer);
    finish();
  };
  const click = () => {
    if (hold.current.spoke) hold.current.spoke = false; // cú bấm sinh ra khi thả tay sau lúc nói
    else if (!state) onSend();
  };

  useEffect(() => () => {
    clearTimeout(hold.current.timer);
    hold.current.session?.stop().catch(() => {});
  }, []);

  const hint = running ? 'Dừng ngay' : state === 'listening' ? 'Thả nút khi nói xong' : state === 'writing' ? 'Đang chép lời nói' : 'Gửi lệnh (giữ để nói)';
  return (
    <button type="button" className={`send-btn ${running ? 'stopping' : ''} ${state}`} onPointerDown={down} onPointerUp={up} onPointerCancel={() => { up(); hold.current.spoke = false; }} onContextMenu={(e) => e.preventDefault()} onClick={click} title={hint} aria-label={hint} data-testid="lumi-send">
      {running ? <Square size={11} color="currentColor" fill="currentColor" /> : <ArrowUp size={17} color="currentColor" strokeWidth={2.2} />}
    </button>
  );
}
