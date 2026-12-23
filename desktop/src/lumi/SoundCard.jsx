import React, { useEffect, useRef, useState } from 'react';
import { sound } from './sound';
import { TIMBRES } from './soundEngine.mjs';

const GROUPS = [
  ['task', 'Công việc'],
  ['safety', 'An toàn'],
  ['mood', 'Biểu cảm'],
  ['ui', 'Thao tác'],
  ['intro', 'Mở và đóng app'],
];

function Volume({ label, value, onCommit, testId }) {
  const [draft, setDraft] = useState(null);
  const shown = draft ?? value;
  const commit = () => { if (draft !== null) { onCommit(draft); setDraft(null); } };
  return (
    <label className="lumi-volume">
      <span>{label}<b>{shown}%</b></span>
      <input
        type="range" min="0" max="100" step="1" value={shown} data-testid={testId}
        onChange={(e) => setDraft(Number(e.target.value))} onPointerUp={commit} onKeyUp={commit} onBlur={commit}
      />
    </label>
  );
}

/** Mục Âm thanh trong Cài đặt: bật tắt, chất âm, âm lượng và nghe thử từng tiếng. */
export default function SoundCard({ settings = {}, onPatch, browse = false }) {
  const [browsing, setBrowsing] = useState(browse);
  const card = useRef(null);
  useEffect(() => { if (browse) card.current.scrollIntoView({ block: 'start' }); }, []);
  const on = settings.glass_sound !== false;
  const timbre = settings.sound_timbre || 'glass';

  async function patch(change, preview) {
    await onPatch(change);
    if (preview) setTimeout(preview, 60);
  }

  return (
    <div ref={card} className="role-card lumi-sound" data-testid="lumi-sound">
      <label className="lumi-sound-head">
        <span>Âm thanh của Lumi</span>
        <input type="checkbox" checked={on} onChange={(e) => patch({ glass_sound: e.target.checked }, () => sound.sfx('boot'))} />
      </label>
      {on && (
        <>
          <div className="mode-choice-grid" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
            {TIMBRES.map((t) => (
              <button key={t.id} type="button" className={`mode-choice-card ${timbre === t.id ? 'active' : ''}`} aria-pressed={timbre === t.id} onClick={() => patch({ sound_timbre: t.id }, () => sound.sfx('done'))}>
                <div style={{ fontWeight: 600, fontSize: 12.5 }}>{t.name}</div>
              </button>
            ))}
          </div>
          <Volume label="Âm lượng hiệu ứng" value={settings.sound_volume ?? 75} testId="sound-volume" onCommit={(v) => patch({ sound_volume: v }, () => sound.sfx('done'))} />
          <Volume label="Âm lượng nhạc theo tác vụ" value={settings.music_volume ?? 62} testId="music-volume" onCommit={(v) => patch({ music_volume: v }, () => sound.track('sunset'))} />
          <button type="button" className="lumi-sound-more" aria-expanded={browsing} onClick={() => { setBrowsing(!browsing); sound.stop(); }}>
            {browsing ? 'Ẩn danh sách' : 'Nghe thử 40 hiệu ứng và 10 bản nhạc'}
          </button>
          {browsing && (
            <div className="lumi-sound-list">
              <h4>Nhạc theo tác vụ, phát một lần</h4>
              <div>{Object.entries(sound.data.tracks).map(([id, s]) => <button key={id} type="button" onClick={() => sound.track(id)}>{s.name}<small>{s.sec} giây</small></button>)}</div>
              {GROUPS.map(([group, title]) => (
                <React.Fragment key={group}>
                  <h4>{title}</h4>
                  <div>{Object.entries(sound.data.sfx).filter(([, s]) => s.group === group).map(([id, s]) => <button key={id} type="button" onClick={() => { sound.stopMusic(); sound.sfx(id); }}>{s.name}</button>)}</div>
                </React.Fragment>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
