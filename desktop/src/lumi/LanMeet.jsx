import React, { useEffect, useRef, useState } from 'react';
import { X } from 'lucide-react';
import LanCanvas from './LanCanvas';

const SHOW_MS = 9000;
const SEEN_KEY = 'lumi-lan-met';

const loadSeen = () => {
  try { return new Set(JSON.parse(sessionStorage.getItem(SEEN_KEY)) || []); } catch { return new Set(); }
};

/**
 * Thẻ nhỏ ở góc khi có điện thoại vừa nối: các Lumi nhảy lại gần nhau. Mỗi máy chỉ hiện một lần trong một lần mở app,
 * vì mạng chập chờn có thể nối lại nhiều lần.
 */
export default function LanMeet({ phones, light }) {
  const seen = useRef(null);
  seen.current ??= loadSeen();
  const [open, setOpen] = useState(false);
  const ids = phones.map((p) => p.id).join('|');

  useEffect(() => {
    const fresh = phones.filter((p) => !seen.current.has(p.id));
    if (!phones.length) setOpen(false);
    if (!fresh.length) return;
    fresh.forEach((p) => seen.current.add(p.id));
    try { sessionStorage.setItem(SEEN_KEY, JSON.stringify([...seen.current])); } catch { /* không nhớ được thì chỉ hiện lại */ }
    setOpen(true);
  }, [ids]);

  useEffect(() => {
    if (!open) return undefined;
    const t = setTimeout(() => setOpen(false), SHOW_MS);
    return () => clearTimeout(t);
  }, [open, ids]);

  if (!open || !phones.length) return null;
  const latency = phones.length === 1 ? phones[0].latency_ms : null;
  return (
    <aside className="lumi-meet no-drag" data-testid="lumi-meet">
      <button type="button" onClick={() => setOpen(false)} title="Đóng" aria-label="Đóng"><X size={13} /></button>
      <LanCanvas names={['PC này', ...phones.map((p) => p.device_name)]} latency={latency} light={light} width={400} />
    </aside>
  );
}
