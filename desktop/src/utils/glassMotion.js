// Lightweight 60fps GPU-friendly Liquid Glass Motion Engine
// Provides: cursor-origin liquid click ripples, local specular spotlight (--mx/--my),
// and subtle 3D perspective tilt on interactive glass cards.

const RIPPLE_SELECTOR = [
  '.chip',
  '.send-btn',
  '.sb-new',
  '.sb-item',
  '.mode-choice-card',
  '.tool-btn',
  '.mini-btn',
  '.win-btn',
  '.sb-icon-btn',
  '.settings-nav-btn',
  '.artifact-open-btn',
  '.canvas-icon-btn',
  '.canvas-seg-btn',
  '.nav-cta',
  '.model-pill',
  '.model-btn',
  '.attach-btn',
].join(',');

const SPOTLIGHT_SELECTOR = '.card, .mode-choice-card, .bubble, .sb-new, .lens-card, .canvas-panel';
const TILT_SELECTOR = '.mode-choice-card';

export function initGlassMotion() {
  if (typeof window === 'undefined') return () => {};
  const prefersReduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  if (prefersReduced) return () => {};

  let rafId = 0;
  let lastEvent = null;
  let activeTiltEl = null;

  function onPointerDown(e) {
    if (e.button !== 0) return;
    const target = e.target?.closest?.(RIPPLE_SELECTOR);
    if (!target) return;

    const rect = target.getBoundingClientRect();
    if (!rect.width || !rect.height) return;

    const size = Math.max(rect.width, rect.height) * 1.45;
    const x = e.clientX - rect.left - size / 2;
    const y = e.clientY - rect.top - size / 2;

    const ripple = document.createElement('span');
    ripple.className = 'glass-ripple';
    ripple.style.width = `${size}px`;
    ripple.style.height = `${size}px`;
    ripple.style.left = `${x}px`;
    ripple.style.top = `${y}px`;
    target.appendChild(ripple);

    window.setTimeout(() => {
      ripple.remove();
    }, 680);
  }

  function processMove() {
    rafId = 0;
    const e = lastEvent;
    if (!e) return;

    // 1. Update spotlight on closest glass surface
    const spotEl = e.target?.closest?.(SPOTLIGHT_SELECTOR);
    if (spotEl) {
      const r = spotEl.getBoundingClientRect();
      spotEl.style.setProperty('--mx', `${(e.clientX - r.left).toFixed(1)}px`);
      spotEl.style.setProperty('--my', `${(e.clientY - r.top).toFixed(1)}px`);
    }

    // 2. Subtle 3D glass tilt on cards
    const tiltEl = e.target?.closest?.(TILT_SELECTOR);
    if (activeTiltEl && activeTiltEl !== tiltEl) {
      activeTiltEl.style.setProperty('--tilt-x', '0deg');
      activeTiltEl.style.setProperty('--tilt-y', '0deg');
      activeTiltEl = null;
    }
    if (tiltEl) {
      const r = tiltEl.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        const nx = (e.clientX - r.left) / r.width - 0.5;
        const ny = (e.clientY - r.top) / r.height - 0.5;
        const rx = (-ny * 6.5).toFixed(2);
        const ry = (nx * 7.5).toFixed(2);
        tiltEl.style.setProperty('--tilt-x', `${rx}deg`);
        tiltEl.style.setProperty('--tilt-y', `${ry}deg`);
        activeTiltEl = tiltEl;
      }
    }
  }

  function onPointerMove(e) {
    lastEvent = e;
    if (!rafId) {
      rafId = window.requestAnimationFrame(processMove);
    }
  }

  function onPointerLeave() {
    if (activeTiltEl) {
      activeTiltEl.style.setProperty('--tilt-x', '0deg');
      activeTiltEl.style.setProperty('--tilt-y', '0deg');
      activeTiltEl = null;
    }
  }

  document.addEventListener('pointerdown', onPointerDown, { passive: true });
  document.addEventListener('pointermove', onPointerMove, { passive: true });
  window.addEventListener('blur', onPointerLeave);

  return () => {
    if (rafId) window.cancelAnimationFrame(rafId);
    document.removeEventListener('pointerdown', onPointerDown);
    document.removeEventListener('pointermove', onPointerMove);
    window.removeEventListener('blur', onPointerLeave);
  };
}
