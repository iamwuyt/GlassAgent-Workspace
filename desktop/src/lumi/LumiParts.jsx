import React, { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, ChevronLeft, ChevronRight, Minimize2, Pause, Play, Plus, SlidersHorizontal, Square } from 'lucide-react';
import Lumi from './Lumi';
import { LUMI_SUGGESTIONS, greetingFor } from './looks';
import { useLumiHome } from './LumiFly';
import { sound } from './sound';

/** Chạm vào Lumi: mỗi lần một phản ứng khác nhau. */
const POKES = [['wink', 'wink_pop', 900], ['smile', 'giggle_trill', 1400], ['happy', 'shy_blush', 1100], ['smile', 'pet_purr', 2000]];

/** Nền của giao diện Lumi: màu trơn, chuyển màu hoặc video. */
export function LumiBackdrop({ wallpaper, mediaUrls }) {
  const ref = useRef(null);
  const src = wallpaper.video ? mediaUrls[wallpaper.video] || wallpaper.url : null;
  useEffect(() => {
    const v = ref.current;
    if (!v) return undefined;
    const sync = () => { if (document.hidden) v.pause(); else v.play()?.catch?.(() => {}); };
    sync();
    document.addEventListener('visibilitychange', sync);
    return () => document.removeEventListener('visibilitychange', sync);
  }, [src]);
  return (
    <div className="lumi-backdrop" style={{ background: wallpaper.css }}>
      {src && <video ref={ref} key={src} src={src} muted loop playsInline preload="metadata" />}
    </div>
  );
}

function usePopover() {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const onKey = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);
  return { open, setOpen, ref };
}

function MenuRow({ icon: Icon, label, hint, value, active, onClick, title, testId, role = 'menuitem' }) {
  return (
    <button type="button" role={role} aria-checked={role === 'menuitem' ? undefined : Boolean(active)} className={`lumi-row ${active ? 'active' : ''}`} onClick={onClick} title={title} data-testid={testId}>
      {Icon && <Icon size={16} />}
      <span className="lumi-row-text">
        <span>{label}</span>
        {hint && <small>{hint}</small>}
      </span>
      {value && <span className="lumi-row-value">{value}</span>}
      {active && <Check size={15} className="lumi-row-check" />}
    </button>
  );
}

export function LumiModeMenu({ modes, current, onPick }) {
  const { open, setOpen, ref } = usePopover();
  const now = modes.find((m) => m.id === current) || modes[0];
  return (
    <div className="lumi-pop-anchor" ref={ref}>
      <button type="button" className="lumi-mode-btn" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)} title="Đổi chế độ" data-testid="lumi-mode">
        {now.label} <ChevronDown size={14} />
      </button>
      {open && (
        <div className="lumi-pop down" role="menu">
          {modes.map((m) => (
            <MenuRow key={m.id} {...m} role="menuitemradio" active={m.id === current} onClick={() => { onPick(m.id); setOpen(false); }} />
          ))}
        </div>
      )}
    </div>
  );
}

/** Nút + cạnh ô nhập: vài việc hay dùng, phần còn lại nằm trong Tùy chọn. */
export function LumiPlusMenu({ items, options, optionsLabel }) {
  const { open, setOpen, ref } = usePopover();
  const [deep, setDeep] = useState(false);
  useEffect(() => { if (!open) setDeep(false); }, [open]);
  const rows = (list) => list.map(({ stay, onClick, toggle, ...item }) => (
    <MenuRow key={item.label} {...item} role={toggle ? 'menuitemcheckbox' : 'menuitem'} onClick={() => { onClick(); if (!stay && !toggle) setOpen(false); }} />
  ));
  return (
    <div className="lumi-pop-anchor" ref={ref}>
      <button type="button" className={`lumi-plus ${open ? 'open' : ''}`} aria-haspopup="menu" aria-expanded={open} aria-label="Thêm" title="Thêm công cụ" onClick={() => setOpen((v) => !v)} data-testid="lumi-plus">
        <Plus size={14} strokeWidth={1.7} />
      </button>
      {open && (
        <div className="lumi-pop up" role="menu">
          {deep ? (
            <>
              <button type="button" role="menuitem" className="lumi-row lumi-row-back" onClick={() => setDeep(false)}><ChevronLeft size={16} /><span className="lumi-row-text">{optionsLabel}</span></button>
              {rows(options)}
            </>
          ) : (
            <>
              {rows(items)}
              <button type="button" role="menuitem" className="lumi-row" onClick={() => setDeep(true)} data-testid="lumi-options"><SlidersHorizontal size={16} /><span className="lumi-row-text">{optionsLabel}</span><ChevronRight size={14} className="lumi-row-go" /></button>
            </>
          )}
        </div>
      )}
    </div>
  );
}

/** Lumi giữa màn hình: 126 px như maket, lớn dần theo chiều cao cửa sổ để giữ đúng tỉ lệ. */
const homeSize = () => Math.round(Math.max(126, Math.min(168, window.innerHeight * 0.19)));
function useHomeSize() {
  const [size, setSize] = useState(homeSize);
  useEffect(() => {
    const fit = () => setSize(homeSize());
    window.addEventListener('resize', fit);
    return () => window.removeEventListener('resize', fit);
  }, []);
  return size;
}

export function LumiHome({ name, slot, seed, light, mood, onPoke }) {
  const greeting = greetingFor(slot, name, seed);
  const pokes = useRef(0);
  const size = useHomeSize();
  const lumiRef = useLumiHome();
  function poke() {
    const [face, tone, ms] = POKES[pokes.current++ % POKES.length];
    onPoke(face, ms);
    sound.sfx(tone);
  }
  return (
    <div className="lumi-home no-drag">
      <button ref={lumiRef} type="button" className="lumi-float" onClick={poke} aria-label="Chạm vào Lumi" data-testid="lumi-poke"><Lumi size={size} light={light} mood={mood} follow onSleep={() => document.hasFocus() && sound.sfx('yawn_idle')} /></button>
      <h1 className="lumi-greeting">{greeting}</h1>
    </div>
  );
}

/** Gợi ý trên ô nhập, chỉ hiện khi đang đứng ở ô nhập còn trống. Giữ con trỏ ở ô nhập khi bấm. */
export function LumiSuggest({ mode, onSuggest, children }) {
  return (
    <div className="lumi-suggest no-drag" data-testid="lumi-suggest" onPointerDown={(e) => e.preventDefault()}>
      {children}
      {(LUMI_SUGGESTIONS[mode] || LUMI_SUGGESTIONS.chat).slice(0, 2).map(([label, text]) => (
        <button type="button" key={label} onClick={() => onSuggest(text)}>{label}</button>
      ))}
    </div>
  );
}

/** Lumi nổi bên phải khi Agent chạy: thanh trạng thái, vòng Lumi và đồng hồ nằm dưới, ngoài vòng. */
export function LumiDock({ mood, light, label, detail, time, paused, held, canPause, onPause, onResume, onStop, onMinimize }) {
  return (
    <div className={`lumi-dock no-drag ${held ? 'held' : ''}`}>
      <div className="lumi-dock-bar" role="status">
        <div className="lumi-dock-text">
          <strong>{label}</strong>
          {detail && <span title={detail}>{detail}</span>}
        </div>
        {held && <button type="button" className="go" onClick={onResume}>Tiếp tục</button>}
        {canPause && !held && (
          <button type="button" onClick={paused ? onResume : onPause} title={paused ? 'Tiếp tục' : 'Tạm dừng'} aria-label={paused ? 'Tiếp tục' : 'Tạm dừng'}>
            {paused ? <Play size={13} /> : <Pause size={13} />}
          </button>
        )}
        <button type="button" onClick={onMinimize} title="Thu nhỏ sang thanh Mini-Bar nổi" aria-label="Thu nhỏ"><Minimize2 size={13} /></button>
        <button type="button" className="stop" onClick={onStop} title="Dừng (Ctrl+Alt+K)" aria-label="Dừng"><Square size={10} fill="currentColor" /></button>
      </div>
      <div className="lumi-dock-orb">
        <Lumi size={82} light={light} mood={mood} />
        <span className="lumi-timer">{time}</span>
      </div>
    </div>
  );
}
