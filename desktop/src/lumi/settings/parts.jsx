import React, { useEffect, useId, useRef, useState } from 'react';
import { ChevronDown, ChevronLeft, ChevronRight, MoreHorizontal } from 'lucide-react';

/** Một trang Cài đặt: tên trang, nhiều nhất một nút cam bên phải, rồi tới các dòng. */
export function Page({ title, back, onBack, action, children }) {
  return (
    <div className="set-page">
      {back && <button type="button" className="set-back" onClick={onBack}><ChevronLeft size={16} /> {back}</button>}
      <header><h2>{title}</h2>{action}</header>
      {children}
    </div>
  );
}

export function Group({ title, side, children, ...rest }) {
  return (
    <section className="set-group" {...rest}>
      {title && <div className="set-group-head"><h3>{title}</h3>{side}</div>}
      {children}
    </section>
  );
}

/** Chấm trạng thái: ok xanh, wait cam, bad đỏ, off xám. */
export const Dot = ({ tone, label }) => <i className={`set-dot ${tone}`} role={label ? 'img' : undefined} aria-label={label} title={label} />;

/** Một dòng: tên bên trái, giá trị hoặc nút bên phải. Có onClick thì cả dòng là nút mở trang con. */
export function Row({ dot, dotLabel, name, note, sub, value, onClick, children, ...rest }) {
  const body = (
    <>
      {dot && <Dot tone={dot} label={dotLabel} />}
      <span className="set-name">{name}{note && <em>{note}</em>}{sub && <small>{sub}</small>}</span>
      {value != null && value !== '' && <span className="set-value">{value}</span>}
      {children}
      {onClick && <ChevronRight size={16} className="set-chev" />}
    </>
  );
  return onClick
    ? <button type="button" className="set-row" onClick={onClick} {...rest}>{body}</button>
    : <div className="set-row" {...rest}>{body}</div>;
}

export function Toggle({ name, sub, dot, checked, onChange, ...rest }) {
  return (
    <label className="set-row">
      {dot && <Dot tone={dot} />}
      <span className="set-name">{name}{sub && <small>{sub}</small>}</span>
      <input type="checkbox" role="switch" className="set-switch" checked={checked} onChange={(e) => onChange(e.target.checked)} {...rest} />
    </label>
  );
}

/** Chọn một trong vài mục, hiện hết trên một hàng. */
export function Choice({ label, items, value, onPick, showLabel = true, ...rest }) {
  const name = useId();
  const picks = (
    <div className="set-choice" role="radiogroup" aria-label={label} {...rest}>
      {items.map(([id, text]) => (
        <label key={id} className={value === id ? 'on' : undefined}>
          <input type="radio" name={name} value={id} checked={value === id} onChange={() => onPick(id)} />{text}
        </label>
      ))}
    </div>
  );
  return showLabel ? <div className="set-row"><span className="set-name">{label}</span>{picks}</div> : picks;
}

/** Ô số hoặc chữ chỉ lưu khi rời ô hoặc nhấn Enter, để không lưu từng phím gõ. */
export function Field({ value, onSave, ...rest }) {
  const [draft, setDraft] = useState(null);
  return (
    <input
      value={draft ?? value} onChange={(e) => setDraft(e.target.value)}
      onBlur={async () => { if (draft !== null && draft !== String(value)) await onSave(draft); setDraft(null); }}
      onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.blur(); }}
      {...rest}
    />
  );
}

/** Thanh kéo: số đổi ngay, thả ra mới lưu. */
export function Slider({ name, value, unit = '%', min = 0, max = 100, onSave, ...rest }) {
  const [draft, setDraft] = useState(null);
  const shown = draft ?? value;
  const commit = async () => { if (draft !== null) { await onSave(draft); setDraft(null); } };
  return (
    <label className="set-row">
      <span className="set-name">{name}</span>
      <input
        type="range" min={min} max={max} value={shown} onChange={(e) => setDraft(Number(e.target.value))}
        onPointerUp={commit} onKeyUp={commit} onBlur={commit} {...rest}
      />
      <span className="set-value num">{shown}{unit}</span>
    </label>
  );
}

/** Phần ít dùng, gập lại sẵn. */
export function Fold({ title, open = false, children, ...rest }) {
  const [shown, setShown] = useState(open);
  return (
    <section className="set-fold" {...rest}>
      <button type="button" className="set-row" aria-expanded={shown} onClick={() => setShown(!shown)}>
        <span className="set-name">{title}</span><ChevronDown size={16} className="set-chev" />
      </button>
      {shown && <div className="set-fold-body">{children}</div>}
    </section>
  );
}

/** Nút ba chấm. items: [chữ, việc làm, nguy hiểm?]. */
export function More({ label, head, items }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    box.current.querySelector('[role=menuitem]').focus();
    const away = (e) => { if (!box.current.contains(e.target)) setOpen(false); };
    const key = (e) => {
      if (e.key !== 'Escape') return;
      e.stopPropagation(); // Esc chỉ đóng bảng này, không đóng cả Cài đặt
      setOpen(false);
      box.current.querySelector('button').focus();
    };
    document.addEventListener('pointerdown', away, true);
    document.addEventListener('keydown', key, true);
    return () => { document.removeEventListener('pointerdown', away, true); document.removeEventListener('keydown', key, true); };
  }, [open]);
  return (
    <span className="set-more" ref={box}>
      <button type="button" className="set-icon" aria-label={label} title={label} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}><MoreHorizontal size={17} /></button>
      {open && (
        <div role="menu" aria-label={label}>
          {head && <small>{head}</small>}
          {items.filter(Boolean).map(([text, act, danger]) => (
            <button type="button" role="menuitem" key={text} className={danger ? 'danger' : undefined} onClick={() => { setOpen(false); act(); }}>{text}</button>
          ))}
        </div>
      )}
    </span>
  );
}

/** Nút cam duy nhất của trang. */
export const Main = ({ children, ...rest }) => <button type="button" className="set-main" {...rest}>{children}</button>;
/** Nút phụ. */
export const Small = ({ children, danger, ...rest }) => <button type="button" className={`set-small${danger ? ' danger' : ''}`} {...rest}>{children}</button>;
export const Empty = ({ children }) => <p className="set-empty">{children}</p>;
