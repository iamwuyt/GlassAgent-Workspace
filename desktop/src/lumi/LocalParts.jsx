import React, { useEffect, useState } from 'react';
import { AlarmClock, BellRing, CloudRain, Music2, Repeat, X, Zap } from 'lucide-react';
import { miniClock, timerRows } from './timers.mjs';

/** Giờ hiện tại, mỗi giây một nhịp, chỉ chạy khi có thứ cần đếm. */
export function useNow(active) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!active) return undefined;
    setNow(Date.now());
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [active]);
  return now;
}

const busy = (timers) => Boolean(timers.items.length || timers.stopwatch || timers.ringing.length);

export function useMiniClock(timers) {
  const now = useNow(busy(timers));
  return miniClock(timers, now);
}

/** Hẹn giờ, báo thức, lời nhắc và đồng hồ bấm giờ, nằm ngay trên ô nhập. */
export function TimerStrip({ timers, onCancel, noise, onNoiseOff, bpm, onBeatOff }) {
  const now = useNow(busy(timers));
  const rows = timerRows(timers, now);
  if (!rows.length && !noise && !bpm) return null;
  return (
    <div className="lumi-timers no-drag" data-testid="lumi-timers">
      {noise && (
        <div>
          <CloudRain size={13} />
          <span>{noise}</span>
          <button type="button" onClick={onNoiseOff} aria-label={`Tắt ${noise}`}><X size={12} /></button>
        </div>
      )}
      {bpm > 0 && (
        <div>
          <Music2 size={13} />
          <span>Máy đếm nhịp</span>
          <b>{bpm}</b>
          <button type="button" onClick={onBeatOff} aria-label="Tắt máy đếm nhịp"><X size={12} /></button>
        </div>
      )}
      {rows.map((r) => (
        <div key={r.id} className={r.ringing ? 'ringing' : ''} role={r.ringing ? 'alert' : undefined}>
          {r.ringing ? <BellRing size={13} /> : r.repeat ? <Repeat size={13} /> : <AlarmClock size={13} />}
          <span title={r.label}>{r.label}</span>
          <b>{r.value}</b>
          <button type="button" onClick={() => onCancel(r.id)} aria-label={r.ringing ? `Tắt chuông ${r.label}` : `Bỏ ${r.label}`}>{r.ringing ? 'Tắt chuông' : <X size={12} />}</button>
        </div>
      ))}
    </div>
  );
}

/** Gợi ý chạy ngay tại máy: bấm là làm luôn, không gọi AI. */
export function LocalChips({ chips, onRun }) {
  if (!chips.length) return null;
  return (
    <div className="lumi-chips" role="group" aria-label="Làm ngay, không tốn token AI" data-testid="lumi-chips">
      {chips.map((c) => (
        <button type="button" key={c.label} onClick={() => onRun(c)} title="Làm ngay tại máy, không tốn token AI"><Zap size={12} /> {c.label}</button>
      ))}
    </div>
  );
}
