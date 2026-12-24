import React, { useEffect, useRef, useState } from 'react';
import { ArrowUpRight, X } from 'lucide-react';
import sections from './guide.json';
import { guideFor } from './guide.mjs';
import Lumi from './Lumi';
import { sound } from './sound';

const GUIDE = guideFor(sections);

function Block({ block }) {
  const List = block.steps ? 'ol' : 'ul';
  return (
    <section className="lumi-guide-block">
      <h4>{block.title}</h4>
      {block.text && <p>{block.text}</p>}
      {block.rows && (
        <List>
          {block.rows.map((r) => (
            <li key={r.k} className={r.tone ? `tone ${r.tone}` : undefined}>
              {block.steps ? r.t : <><b>{r.k}</b><span>{r.t}</span></>}
            </li>
          ))}
        </List>
      )}
      {block.say && <div className="lumi-guide-say">{block.say.map((s) => <q key={s}>{s}</q>)}</div>}
    </section>
  );
}

/** Trung tâm Hướng dẫn: 6 chuyên mục, mỗi mục có nút đi tắt tới đúng trang Cài đặt. */
export default function GuideCenter({ light, onLink, onReplayTour, onClose }) {
  const [at, setAt] = useState(0);
  const panel = useRef(null);
  const page = useRef(null);
  const s = GUIDE[at];

  useEffect(() => {
    const back = document.activeElement;
    panel.current.focus();
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => { window.removeEventListener('keydown', onKey); back?.focus?.(); };
  }, []);
  useEffect(() => { page.current.scrollTop = 0; }, [at]);

  return (
    <div className="modal-overlay no-drag" onClick={onClose}>
      <section ref={panel} tabIndex={-1} className="lumi-guide" role="dialog" aria-modal="true" aria-label="Trung tâm Hướng dẫn GlassAgent" data-testid="lumi-guide" onClick={(e) => e.stopPropagation()}>
        <header>
          <h2>Trung tâm Hướng dẫn GlassAgent</h2>
          <button type="button" className="sb-icon-btn" aria-label="Đóng hướng dẫn" onClick={onClose}><X size={16} /></button>
        </header>
        <nav aria-label="Chuyên mục hướng dẫn">
          {GUIDE.map((x, i) => (
            <button type="button" key={x.id} aria-current={i === at ? 'page' : undefined} onClick={() => { setAt(i); sound.sfx('blink'); }}>
              <i aria-hidden="true">{i + 1}</i>{x.title}
            </button>
          ))}
          <button type="button" className="replay" onClick={onReplayTour}>Chạy lại hướng dẫn tương tác từng bước</button>
        </nav>
        <article ref={page} aria-live="polite">
          <div className="lumi-guide-head">
            <Lumi size={72} light={light} mood={s.mood} />
            <div><h3>{s.title}</h3><p>{s.lead}</p></div>
          </div>
          {s.blocks.map((b) => <Block key={b.title} block={b} />)}
          <div className="lumi-guide-links">
            {s.links.map((l) => <button type="button" key={l.to} onClick={() => onLink(l.to)}>{l.label} <ArrowUpRight size={14} /></button>)}
          </div>
        </article>
      </section>
    </div>
  );
}
