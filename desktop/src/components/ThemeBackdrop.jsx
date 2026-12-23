import React, { useEffect, useRef, useState } from 'react';

export const CLASSIC_VIDEO =
  'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260826_124724_bc041163-d651-425f-aea3-2acc1efc2c96.mp4';
const TERRANOVA_VIDEO =
  'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260816_125506_3a597378-ec85-4ebd-bd22-03b45508ac62.mp4';
const LUMEN_VIDEO =
  'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260813_115057_94c3699b-0fd1-4124-bcf3-3626bb8c1f77.mp4';
const EQUILIBRIUM_VIDEO =
  'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260511_230229_7c9bc431-46cf-489a-948d-e8144d8eb5d4.mp4';
const CONSENTINEL_VIDEO =
  'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260912_105953_21ad8049-9088-4a00-bad3-aee6b5575a2b.mp4';
const CONSENTINEL_POSTER =
  'https://d8j0ntlcm91z4.cloudfront.net/user_38xzZboKViGWJOttwIXH07lWA1P/hf_20260912_105822_bf7c2d53-9957-4521-bbbf-7c1ab7a70130.png';

const LUMEN_V = ['12.6%', '37.5%', '61.9%', '86.2%'];
const LUMEN_H = ['32.7%', '71.4%'];
const CUBE_LABELS = ['Design', 'Build', 'Web'];

function DesignWorldCubeBg({ active = false, dimmed = false }) {
  const canvasRef = useRef(null);
  const stateRef = useRef({
    rotX: -0.42,
    rotY: 0.62,
    rotZ: 0.18,
    vx: 0.0012,
    vy: 0.0035,
  });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    // When inactive, stop rAF completely (0% GPU/CPU) while preserving last drawn frame for silky crossfade
    if (!active) return;

    let rafId = 0;
    let dragging = false;
    let lastX = 0;
    let lastY = 0;

    const verts = [
      [-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1],
      [-1, -1,  1], [1, -1,  1], [1, 1,  1], [-1, 1,  1],
    ];
    const faces = [
      [0, 1, 2, 3], [4, 5, 6, 7],
      [0, 1, 5, 4], [2, 3, 7, 6],
      [0, 3, 7, 4], [1, 2, 6, 5],
    ];

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = canvas.clientWidth || window.innerWidth;
      const h = canvas.clientHeight || window.innerHeight;
      canvas.width = Math.floor(w * dpr);
      canvas.height = Math.floor(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function rotatePoint([x, y, z]) {
      const { rotX, rotY, rotZ } = stateRef.current;
      const cy = Math.cos(rotY), sy = Math.sin(rotY);
      const x1 = x * cy + z * sy;
      const z1 = -x * sy + z * cy;
      const cx = Math.cos(rotX), sx = Math.sin(rotX);
      const y2 = y * cx - z1 * sx;
      const z2 = y * sx + z1 * cx;
      const cz = Math.cos(rotZ), sz = Math.sin(rotZ);
      const x3 = x1 * cz - y2 * sz;
      const y3 = x1 * sz + y2 * cz;
      return [x3, y3, z2];
    }

    function drawHeadline(w, h, offsetX = 0, offsetY = 0, color = '#e9e9e9', scaleMul = 1) {
      const fs = Math.min(h * 0.18, w * 0.105) * scaleMul;
      ctx.save();
      ctx.font = `800 ${fs}px 'Poppins', 'Inter', sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = color;
      const cx = w * 0.505 + offsetX;
      const cy = h * 0.46 + offsetY;
      const gap = fs * 1.04;
      CUBE_LABELS.forEach((line, idx) => {
        ctx.fillText(line, cx, cy + (idx - 1) * gap);
      });
      ctx.restore();
    }

    function render() {
      if (document.hidden) {
        rafId = 0;
        return;
      }
      const w = canvas.clientWidth || window.innerWidth;
      const h = canvas.clientHeight || window.innerHeight;
      const st = stateRef.current;

      ctx.fillStyle = '#000000';
      ctx.fillRect(0, 0, w, h);

      ctx.save();
      ctx.globalAlpha = dimmed ? 0.12 : 0.34;
      drawHeadline(w, h, 0, 0, '#e9e9e9', 1);
      ctx.restore();

      if (!dragging) {
        st.rotY += st.vy;
        st.rotX += st.vx;
        st.vy = st.vy * 0.96 + 0.0035 * 0.04;
        st.vx = st.vx * 0.96 + 0.0012 * 0.04;
      }

      const size = Math.min(h * 0.22, w * 0.155);
      const centerX = w * 0.512;
      const centerY = h * 0.48;
      const fov = 5.4;

      const projected = verts.map((v) => {
        const [rx, ry, rz] = rotatePoint(v);
        const persp = fov / (fov - rz * 0.85);
        return {
          x: centerX + rx * size * persp,
          y: centerY + ry * size * persp,
          z: rz,
        };
      });

      const sortedFaces = faces
        .map((f) => {
          const pts = f.map((idx) => projected[idx]);
          const avgZ = pts.reduce((s, p) => s + p.z, 0) / 4;
          return { pts, avgZ };
        })
        .sort((a, b) => a.avgZ - b.avgZ);

      sortedFaces.forEach(({ pts, avgZ }, fi) => {
        const isFront = avgZ > 0;
        ctx.save();
        ctx.beginPath();
        ctx.moveTo(pts[0].x, pts[0].y);
        for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i].x, pts[i].y);
        ctx.closePath();

        ctx.save();
        ctx.clip();
        ctx.fillStyle = isFront ? 'rgba(18, 22, 32, 0.28)' : 'rgba(10, 12, 18, 0.18)';
        ctx.fillRect(0, 0, w, h);

        const shift = isFront ? 9 : 5;
        ctx.globalCompositeOperation = 'screen';
        ctx.globalAlpha = dimmed ? 0.16 : (isFront ? 0.58 : 0.28);
        drawHeadline(w, h, -shift + Math.sin(st.rotY) * 14, -shift * 0.4, '#ff5c7c', 1.12);
        drawHeadline(w, h, 0, Math.cos(st.rotX) * 8, '#7dffb3', 1.10);
        drawHeadline(w, h, shift - Math.sin(st.rotY) * 14, shift * 0.4, '#5cb8ff', 1.08);
        ctx.restore();

        const grad = ctx.createLinearGradient(pts[0].x, pts[0].y, pts[2].x, pts[2].y);
        grad.addColorStop(0, isFront ? 'rgba(255,255,255,0.22)' : 'rgba(255,255,255,0.06)');
        grad.addColorStop(0.5, 'rgba(175,221,255,0.04)');
        grad.addColorStop(1, isFront ? 'rgba(255,255,255,0.14)' : 'rgba(255,255,255,0.03)');
        ctx.fillStyle = grad;
        ctx.fill();

        ctx.lineWidth = isFront ? 1.8 : 0.9;
        ctx.strokeStyle = isFront
          ? (fi % 2 === 0 ? 'rgba(255, 255, 255, 0.78)' : 'rgba(175, 221, 255, 0.72)')
          : 'rgba(255, 255, 255, 0.22)';
        ctx.stroke();
        ctx.restore();
      });

      rafId = requestAnimationFrame(render);
    }

    function onVisibility() {
      if (!document.hidden && !rafId) {
        rafId = requestAnimationFrame(render);
      }
    }

    function onDown(e) {
      dragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
    }
    function onMove(e) {
      if (!dragging) return;
      const dx = (e.clientX - lastX) * 0.009;
      const dy = (e.clientY - lastY) * 0.009;
      stateRef.current.rotY += dx;
      stateRef.current.rotX += dy;
      stateRef.current.vy = dx;
      stateRef.current.vx = dy;
      lastX = e.clientX;
      lastY = e.clientY;
    }
    function onUp() {
      dragging = false;
    }

    resize();
    window.addEventListener('resize', resize);
    document.addEventListener('visibilitychange', onVisibility);
    canvas.addEventListener('pointerdown', onDown);
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    rafId = requestAnimationFrame(render);

    return () => {
      if (rafId) cancelAnimationFrame(rafId);
      window.removeEventListener('resize', resize);
      document.removeEventListener('visibilitychange', onVisibility);
      canvas.removeEventListener('pointerdown', onDown);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
  }, [active, dimmed]);

  return (
    <div className="dw-backdrop">
      <canvas ref={canvasRef} className="dw-canvas" />
    </div>
  );
}

export default function ThemeBackdrop({ themePack, chatMode, hasMessages, mediaUrls = {} }) {
  const [waveKey, setWaveKey] = useState(0);
  const [leavingMode, setLeavingMode] = useState(null);
  const lastModeRef = useRef(chatMode);
  const leaveTimerRef = useRef(null);

  const chatVidRef = useRef(null);
  const imgVidRef = useRef(null);
  const agentVidRef = useRef(null);
  const codeVidRef = useRef(null);

  const terranovaSrc = mediaUrls.terranova || TERRANOVA_VIDEO;
  const consentinelSrc = mediaUrls.consentinel || CONSENTINEL_VIDEO;
  const consentinelPoster = mediaUrls.consentinel_poster || CONSENTINEL_POSTER;
  const lumenSrc = mediaUrls.lumen || LUMEN_VIDEO;
  const equilibriumSrc = mediaUrls.equilibrium || EQUILIBRIUM_VIDEO;

  useEffect(() => {
    if (chatMode !== lastModeRef.current) {
      const prev = lastModeRef.current;
      lastModeRef.current = chatMode;
      setLeavingMode(prev);
      setWaveKey((k) => k + 1);
      if (leaveTimerRef.current) clearTimeout(leaveTimerRef.current);
      leaveTimerRef.current = setTimeout(() => {
        setLeavingMode(null);
      }, 640);
    }
  }, [chatMode]);

  useEffect(() => {
    return () => {
      if (leaveTimerRef.current) clearTimeout(leaveTimerRef.current);
    };
  }, []);

  // Pause all hidden background videos to save GPU; only play the active slot when window is visible
  useEffect(() => {
    const map = {
      chat: chatVidRef.current,
      image_gen: imgVidRef.current,
      agent: agentVidRef.current,
      code_studio: codeVidRef.current,
    };

    function syncPlayback() {
      const isStudio = themePack === 'studio_trio';
      const hidden = typeof document !== 'undefined' && document.hidden;
      Object.entries(map).forEach(([mode, vid]) => {
        if (!vid) return;
        if (isStudio && !hidden && chatMode === mode) {
          const p = vid.play();
          if (p && typeof p.catch === 'function') p.catch(() => {});
        } else {
          try {
            vid.pause();
          } catch (_) {}
        }
      });
    }

    syncPlayback();
    document.addEventListener('visibilitychange', syncPlayback);
    return () => {
      document.removeEventListener('visibilitychange', syncPlayback);
    };
  }, [themePack, chatMode, terranovaSrc, consentinelSrc, lumenSrc, equilibriumSrc]);

  if (themePack !== 'studio_trio') return null;

  const slotCls = (mode, extra = '') =>
    `theme-slot ${extra} ${chatMode === mode ? 'is-active' : leavingMode === mode ? 'is-leaving' : ''}`.trim();

  return (
    <>
      <div className={slotCls('chat')}>
        <video
          ref={chatVidRef}
          className="stage-video terranova-video"
          src={terranovaSrc}
          muted
          loop
          playsInline
          preload="metadata"
        />
        <svg className="glass-defs" width="0" height="0" aria-hidden="true" focusable="false">
          <defs>
            <filter
              id="liquid-glass-refraction"
              x="-30%"
              y="-30%"
              width="160%"
              height="160%"
              colorInterpolationFilters="sRGB"
            >
              <feTurbulence type="fractalNoise" baseFrequency="0.012 0.015" numOctaves="3" result="noise" />
              <feColorMatrix
                in="SourceAlpha"
                type="matrix"
                result="boosted_alpha"
                values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 100 0"
              />
              <feGaussianBlur in="boosted_alpha" stdDeviation="45" result="blurred_alpha" />
              <feComponentTransfer in="blurred_alpha" result="edge_mask">
                <feFuncA type="linear" slope="-1.3" intercept="1" />
              </feComponentTransfer>
              <feComposite in="noise" in2="edge_mask" operator="arithmetic" k1="1" k2="0" k3="0" k4="0" result="masked_noise" />
              <feDisplacementMap in="SourceGraphic" in2="masked_noise" scale="65" xChannelSelector="R" yChannelSelector="G" result="red_displaced" />
              <feColorMatrix in="red_displaced" type="matrix" result="red" values="1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0" />
              <feDisplacementMap in="SourceGraphic" in2="masked_noise" scale="56" xChannelSelector="R" yChannelSelector="G" result="green_displaced" />
              <feColorMatrix in="green_displaced" type="matrix" result="green" values="0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0" />
              <feDisplacementMap in="SourceGraphic" in2="masked_noise" scale="47" xChannelSelector="R" yChannelSelector="G" result="blue_displaced" />
              <feColorMatrix in="blue_displaced" type="matrix" result="blue" values="0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0" />
              <feBlend in="red" in2="green" mode="screen" result="rg" />
              <feBlend in="rg" in2="blue" mode="screen" result="chromatic_dispersion" />
            </filter>
          </defs>
        </svg>
        <div className="tn-rule tn-rule--left" aria-hidden="true">
          <span className="tn-rule__seg tn-rule__seg--end" />
          <span className="tn-rule__plus">+</span>
          <span className="tn-rule__seg tn-rule__seg--mid" />
          <span className="tn-rule__plus">+</span>
          <span className="tn-rule__seg tn-rule__seg--end" />
        </div>
        <div className="tn-rule tn-rule--right" aria-hidden="true">
          <span className="tn-rule__seg tn-rule__seg--end" />
          <span className="tn-rule__plus">+</span>
          <span className="tn-rule__seg tn-rule__seg--mid" />
          <span className="tn-rule__plus">+</span>
          <span className="tn-rule__seg tn-rule__seg--end" />
        </div>
      </div>

      <div className={slotCls('image_gen')}>
        <video
          ref={imgVidRef}
          className="stage-video consentinel-video"
          poster={consentinelPoster}
          src={consentinelSrc}
          muted
          loop
          playsInline
          preload="metadata"
          disablePictureInPicture
        />
        <div className="consentinel-tint" aria-hidden="true" />
      </div>

      <div className={slotCls('agent')}>
        <video
          ref={agentVidRef}
          className="stage-video lumen-video"
          src={lumenSrc}
          muted
          loop
          playsInline
          preload="metadata"
        />
        <div className="lumen-grid" aria-hidden="true">
          <div className="lumen-scanline" />
          {LUMEN_V.map((left, i) => (
            <div key={`v-${i}`} className="lumen-v" style={{ left }} />
          ))}
          {LUMEN_H.map((top, i) => (
            <div key={`h-${i}`} className="lumen-h" style={{ top }} />
          ))}
          {LUMEN_H.map((top, hi) =>
            LUMEN_V.map((left, vi) => (
              <div key={`p-${hi}-${vi}`} className="lumen-plus" style={{ top, left }}>
                <span className="lumen-plus-h" />
                <span className="lumen-plus-v" />
              </div>
            ))
          )}
          {!hasMessages && (
            <>
              <div className="lumen-node-tag" style={{ top: '16%', left: '14%' }}>
                <span><i className="lumen-live-dot" />[ CORE_AGENT ]</span>
                <small>Autonomous Chrome CDP và Vision</small>
              </div>
              <div className="lumen-node-tag" style={{ top: '26%', right: '14%', textAlign: 'right' }}>
                <span>[ CONNECTED ]<i className="lumen-live-dot" style={{ marginLeft: 6, marginRight: 0 }} /></span>
                <small>Multi-provider Key Pool</small>
              </div>
            </>
          )}
        </div>
      </div>

      <div className={slotCls('web_builder', 'theme-slot-cube')}>
        <DesignWorldCubeBg
          active={chatMode === 'web_builder'}
          dimmed={hasMessages}
        />
      </div>

      <div className={slotCls('code_studio')}>
        <video
          ref={codeVidRef}
          className="stage-video equilibrium-video"
          src={equilibriumSrc}
          muted
          loop
          playsInline
          preload="metadata"
        />
      </div>

      {waveKey > 0 && (
        <div
          key={`wave-${waveKey}`}
          className={`theme-refraction-wave wave-mode-${chatMode}`}
          aria-hidden="true"
        />
      )}
    </>
  );
}
