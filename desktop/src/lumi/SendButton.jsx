import React, { useEffect, useRef, useState } from 'react';
import { ArrowUp, Square } from 'lucide-react';
import { api } from '../services/api';
import { HOLD_MS, record } from './voice.mjs';

/**
 * Nút gửi của giao diện Lumi: mũi tên nằm giữa vòng Lumi (`ring`), bấm để gửi, giữ để nói.
 * Lời nói được đưa vào ô nhập cho người dùng xem lại, không tự gửi đi.
 */
export default function SendButton({ ring, running, onSend, onText, onState, onError }) {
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

  // Giữ Ctrl + phím cách cũng để nói, không cần rời tay khỏi bàn phím.
  const press = useRef(null);
  press.current = { ready: !running && !state, begin, up };
  useEffect(() => {
    let held = false;
    const onDown = (e) => {
      if (!e.ctrlKey || e.code !== 'Space' || e.altKey || e.shiftKey) return;
      e.preventDefault();
      if (held || e.repeat || !press.current.ready) return;
      held = true;
      hold.current.pressed = true;
      hold.current.timer = setTimeout(() => press.current.begin(), HOLD_MS);
    };
    const release = () => {
      if (!held) return;
      held = false;
      press.current.up();
      hold.current.spoke = false; // thả phím không sinh ra cú bấm như thả chuột
    };
    const onUp = (e) => { if (e.code === 'Space' || e.key === 'Control') release(); };
    window.addEventListener('keydown', onDown);
    window.addEventListener('keyup', onUp);
    window.addEventListener('blur', release);
    return () => {
      window.removeEventListener('keydown', onDown);
      window.removeEventListener('keyup', onUp);
      window.removeEventListener('blur', release);
    };
  }, []);

  useEffect(() => () => {
    clearTimeout(hold.current.timer);
    hold.current.session?.stop().catch(() => {});
  }, []);

  const hint = running ? 'Dừng ngay' : state === 'listening' ? 'Thả nút khi nói xong' : state === 'writing' ? 'Đang chép lời nói' : 'Gửi lệnh (giữ nút hoặc giữ Ctrl + phím cách để nói)';
  return (
    <button type="button" className={`send-btn ${running ? 'stopping' : ''} ${state}`} onPointerDown={down} onPointerUp={up} onPointerCancel={() => { up(); hold.current.spoke = false; }} onContextMenu={(e) => e.preventDefault()} onClick={click} title={hint} aria-label={hint} data-testid="lumi-send">
      {ring}
      {running ? <Square size={11} color="currentColor" fill="currentColor" /> : <ArrowUp size={15} color="currentColor" strokeWidth={2.6} />}
    </button>
  );
}
