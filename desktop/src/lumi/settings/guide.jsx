import React from 'react';
import { ArrowUpRight } from 'lucide-react';
import sections from '../guide.json';
import { guideFor } from '../guide.mjs';
import Lumi from '../Lumi';
import { Group, Page, Row, Small } from './parts';

const GUIDE = guideFor(sections);

function Block({ block }) {
  const List = block.steps ? 'ol' : 'ul';
  return (
    <section>
      <h3>{block.title}</h3>
      {block.text && <p>{block.text}</p>}
      {block.rows && (
        <List>
          {block.rows.map((r) => <li key={r.k} className={r.tone ? `tone ${r.tone}` : undefined}>{block.steps ? r.t : <><b>{r.k}</b><span>{r.t}</span></>}</li>)}
        </List>
      )}
      {block.say && <div className="lumi-guide-say">{block.say.map((s) => <q key={s}>{s}</q>)}</div>}
    </section>
  );
}

/** Trung tâm Hướng dẫn: 8 chuyên mục, mỗi mục có nút đi tắt tới đúng trang Cài đặt. */
export function GuidePage({ title, topic, setTopic, onLink, onReplayTour, light }) {
  const s = GUIDE.find((x) => x.id === topic);
  if (!s) {
    return (
      <Page title={title} key="list">
        <Group data-testid="lumi-guide">{GUIDE.map((x) => <Row key={x.id} name={x.title} onClick={() => setTopic(x.id)} />)}</Group>
        <Row name="Xem lại hướng dẫn từng bước" onClick={onReplayTour} />
      </Page>
    );
  }
  return (
    <Page title={s.title} key={s.id} back={title} onBack={() => setTopic(null)}>
      <article className="lumi-guide">
        <div className="lumi-guide-head"><Lumi size={64} light={light} mood={s.mood} /><p>{s.lead}</p></div>
        {s.blocks.map((b) => <Block key={b.title} block={b} />)}
        <div className="lumi-guide-links">{s.links.map((l) => <Small key={l.to} onClick={() => onLink(l.to)}>{l.label} <ArrowUpRight size={14} /></Small>)}</div>
      </article>
    </Page>
  );
}
