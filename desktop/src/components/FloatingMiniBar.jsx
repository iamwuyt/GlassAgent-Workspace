import React, { useEffect, useRef, useState } from 'react';
import { Maximize2, Square, Sun, Moon, Play, Pause, Settings } from 'lucide-react';

function formatTime(sec) {
  const s = Math.max(0, Number(sec) || 0);
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

export default function FloatingMiniBar({
  agentStatus = 'idle',
  statusText = '',
  remainingSec = 300,
  steps = [],
  pendingApproval = null,
  quotaInfo = null,
  defaultDark = false,
  canPause = false,
  onDecision,
  onResumeQuota,
  onPause,
  onResume,
  onStop,
  exiting = false,
  onExpand,
}) {
  const [collapsed, setCollapsed] = useState(false);
  const [darkGlass, setDarkGlass] = useState(Boolean(defaultDark));
  const [fadingStepIds, setFadingStepIds] = useState(() => new Set());
  const [dismissedStepIds, setDismissedStepIds] = useState(() => new Set());
  const fadeTimersRef = useRef({});

  const ringCanvasRef = useRef(null);
  const waveCanvasRef = useRef(null);
  const cardRef = useRef(null);

  const visualState = pendingApproval
    ? 'approval'
    : quotaInfo
      ? 'paused'
      : agentStatus === 'running'
        ? 'running'
        : agentStatus === 'waiting_approval'
          ? 'approval'
          : agentStatus === 'paused_quota' || agentStatus === 'paused_user'
            ? 'paused'
            : 'done';

  // Auto-resize Electron floating pill window
  useEffect(() => {
    if (collapsed) {
      window.glassElectron?.resizePill?.(236);
    } else if (pendingApproval) {
      window.glassElectron?.resizePill?.(580);
    } else if (quotaInfo) {
      window.glassElectron?.resizePill?.(548);
    } else {
      window.glassElectron?.resizePill?.(492);
    }
  }, [collapsed, pendingApproval, quotaInfo]);

  // Expand card automatically if approval or quota prompt arrives while collapsed
  useEffect(() => {
    if ((pendingApproval || quotaInfo) && collapsed) {
      setCollapsed(false);
    }
  }, [pendingApproval, quotaInfo, collapsed]);

  // Organic Iridescent Liquid-Glass Ring Animation
  useEffect(() => {
    const canvas = ringCanvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined;

    let rafId = 0;

    function drawRing(now) {
      const t = now * 0.001;
      const W = canvas.width;
      const H = canvas.height;
      const cx = W / 2;
      const cy = H / 2;
      ctx.clearRect(0, 0, W, H);

      const isActive = visualState === 'running' || visualState === 'approval';
      const speed = visualState === 'running' ? 1.0 : visualState === 'approval' ? 1.35 : 0.28;
      const wobbleAmp = isActive ? 5.6 : 2.1;

      const baseR = 140;
      const stepsN = 180;

      // Ambient halo
      const haloGrad = ctx.createRadialGradient(cx, cy, baseR - 22, cx, cy, baseR + 40);
      if (visualState === 'approval') {
        haloGrad.addColorStop(0, 'rgba(245, 158, 11, 0)');
        haloGrad.addColorStop(0.55, 'rgba(245, 158, 11, 0.22)');
        haloGrad.addColorStop(1, 'rgba(245, 158, 11, 0)');
      } else if (!darkGlass) {
        haloGrad.addColorStop(0, 'rgba(255, 255, 255, 0)');
        haloGrad.addColorStop(0.55, 'rgba(120, 145, 185, 0.20)');
        haloGrad.addColorStop(1, 'rgba(120, 145, 185, 0)');
      } else {
        haloGrad.addColorStop(0, 'rgba(56, 189, 248, 0)');
        haloGrad.addColorStop(0.55, 'rgba(139, 92, 246, 0.24)');
        haloGrad.addColorStop(1, 'rgba(56, 189, 248, 0)');
      }
      ctx.fillStyle = haloGrad;
      ctx.beginPath();
      ctx.arc(cx, cy, baseR + 40, 0, Math.PI * 2);
      ctx.fill();

      function buildPath(phaseOffset, radOffset, ampScale) {
        ctx.beginPath();
        for (let i = 0; i <= stepsN; i += 1) {
          const a = (i / stepsN) * Math.PI * 2;
          const w1 = Math.sin(a * 3 + t * 1.45 * speed + phaseOffset) * wobbleAmp * ampScale;
          const w2 = Math.cos(a * 5 - t * 1.1 * speed + phaseOffset * 1.7) * (wobbleAmp * 0.56) * ampScale;
          const w3 = Math.sin(a * 7 + t * 0.8 * speed) * (wobbleAmp * 0.24) * ampScale;
          const r = baseR + radOffset + w1 + w2 + w3;
          const x = cx + Math.cos(a) * r;
          const y = cy + Math.sin(a) * r;
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.closePath();
      }

      // Layer 1: Base translucent glass torus body
      ctx.save();
      buildPath(0, 0, 1);
      ctx.lineWidth = 28;
      ctx.strokeStyle = !darkGlass ? 'rgba(215, 224, 238, 0.56)' : 'rgba(220, 232, 255, 0.16)';
      ctx.shadowColor = !darkGlass ? 'rgba(15, 23, 42, 0.18)' : 'rgba(0, 0, 0, 0.48)';
      ctx.shadowBlur = 18;
      ctx.shadowOffsetY = 6;
      ctx.stroke();
      ctx.restore();

      // Layer 2: Prismatic chromatic dispersion ribbons
      const ribbons = [
        { phase: 0.0, rad: -5, width: 10, c1: 'rgba(56, 189, 248, 0.72)', c2: 'rgba(244, 114, 182, 0.65)', c3: 'rgba(250, 204, 21, 0.58)' },
        { phase: 1.5, rad: 4, width: 9, c1: 'rgba(167, 139, 250, 0.64)', c2: 'rgba(34, 211, 238, 0.68)', c3: 'rgba(251, 146, 60, 0.55)' },
        { phase: 3.0, rad: 0, width: 7, c1: 'rgba(255, 255, 255, 0.85)', c2: 'rgba(148, 163, 184, 0.55)', c3: 'rgba(255, 255, 255, 0.90)' },
      ];

      ribbons.forEach((rb, idx) => {
        ctx.save();
        buildPath(rb.phase, rb.rad, 1.05);
        const angle = t * 0.45 * speed + idx * 1.1;
        const gx1 = cx + Math.cos(angle) * baseR;
        const gy1 = cy + Math.sin(angle) * baseR;
        const gx2 = cx - Math.cos(angle) * baseR;
        const gy2 = cy - Math.sin(angle) * baseR;
        const g = ctx.createLinearGradient(gx1, gy1, gx2, gy2);
        if (visualState === 'approval') {
          g.addColorStop(0, 'rgba(251, 191, 36, 0.86)');
          g.addColorStop(0.5, 'rgba(255, 255, 255, 0.9)');
          g.addColorStop(1, 'rgba(249, 115, 22, 0.82)');
        } else {
          g.addColorStop(0, rb.c1);
          g.addColorStop(0.5, rb.c2);
          g.addColorStop(1, rb.c3);
        }
        ctx.lineWidth = rb.width;
        ctx.strokeStyle = g;
        ctx.globalCompositeOperation = !darkGlass ? 'source-over' : 'screen';
        ctx.stroke();
        ctx.restore();
      });

      // Layer 3: Inner refraction rim
      ctx.save();
      buildPath(0.6, -10, 0.9);
      ctx.lineWidth = 3.2;
      ctx.strokeStyle = !darkGlass ? 'rgba(51, 65, 85, 0.30)' : 'rgba(255, 255, 255, 0.38)';
      ctx.stroke();
      ctx.restore();

      // Layer 4: Outer specular highlight
      ctx.save();
      buildPath(-0.4, 9, 1.02);
      const specGrad = ctx.createLinearGradient(cx - 120, cy - 120, cx + 120, cy + 120);
      specGrad.addColorStop(0, 'rgba(255, 255, 255, 0.95)');
      specGrad.addColorStop(0.45, 'rgba(255, 255, 255, 0.20)');
      specGrad.addColorStop(1, 'rgba(255, 255, 255, 0.80)');
      ctx.lineWidth = 4.2;
      ctx.strokeStyle = specGrad;
      ctx.stroke();
      ctx.restore();

      rafId = requestAnimationFrame(drawRing);
    }

    rafId = requestAnimationFrame(drawRing);
    return () => cancelAnimationFrame(rafId);
  }, [visualState, darkGlass]);

  // Damped Harmonic Sine Waveform at Card Footer
  useEffect(() => {
    const waveCanvas = waveCanvasRef.current;
    if (!waveCanvas || collapsed) return undefined;
    const wctx = waveCanvas.getContext('2d');
    if (!wctx) return undefined;

    let rafId = 0;

    function drawWave(now) {
      const t = now * 0.001;
      const W = waveCanvas.width;
      const H = waveCanvas.height;
      const midY = H * 0.52;
      wctx.clearRect(0, 0, W, H);

      const isActive = visualState === 'running' || visualState === 'approval';
      const speed = visualState === 'running' ? 2.4 : visualState === 'approval' ? 3.2 : 0.65;
      const ampBase = isActive ? 22 : visualState === 'done' ? 8 : 5;

      wctx.save();
      wctx.beginPath();
      const padX = 12;
      const span = W - padX * 2;
      const pts = 180;

      for (let i = 0; i <= pts; i += 1) {
        const u = i / pts;
        const x = padX + u * span;
        const rise = Math.min(1, u / 0.14);
        const decay = Math.exp(-2.15 * Math.max(0, u - 0.16));
        const env = rise * decay;

        const carrier =
          Math.sin(u * Math.PI * 11.2 - t * speed) * 0.85 +
          Math.sin(u * Math.PI * 6.4 + t * speed * 0.45) * 0.22;
        const y = midY + carrier * ampBase * env;

        if (i === 0) wctx.moveTo(x, y);
        else wctx.lineTo(x, y);
      }

      wctx.lineWidth = 3.2;
      wctx.lineCap = 'round';
      wctx.lineJoin = 'round';
      if (visualState === 'approval') {
        wctx.strokeStyle = !darkGlass ? '#d97706' : '#fbbf24';
      } else {
        wctx.strokeStyle = !darkGlass ? '#111827' : 'rgba(248, 250, 252, 0.90)';
      }
      wctx.stroke();
      wctx.restore();

      rafId = requestAnimationFrame(drawWave);
    }

    rafId = requestAnimationFrame(drawWave);
    return () => cancelAnimationFrame(rafId);
  }, [visualState, darkGlass, collapsed]);

  function handleCardPointerMove(e) {
    const el = cardRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const rx = ((e.clientX - rect.left) / rect.width) * 100;
    const ry = ((e.clientY - rect.top) / rect.height) * 100;
    el.style.setProperty('--mx', `${Math.max(0, Math.min(100, rx))}%`);
    el.style.setProperty('--my', `${Math.max(0, Math.min(100, ry))}%`);
  }

  const cardTitle =
    visualState === 'running'
      ? 'Trợ lý đang xử lý'
      : visualState === 'approval'
        ? 'Cần xác nhận'
        : visualState === 'paused'
          ? 'Tạm dừng'
          : agentStatus === 'idle' && (!steps || steps.length === 0)
            ? 'GlassAgent sẵn sàng'
            : 'Hoàn thành tác vụ';

  const statusTooltip =
    visualState === 'running'
      ? 'Đang chạy'
      : visualState === 'approval'
        ? 'Chờ duyệt'
        : visualState === 'paused'
          ? 'Tạm dừng'
          : 'Sẵn sàng';

  useEffect(() => {
    const timers = fadeTimersRef.current;
    if (!steps || steps.length <= 1) {
      Object.values(timers).forEach((t) => clearTimeout(t));
      fadeTimersRef.current = {};
      setFadingStepIds(new Set());
      setDismissedStepIds(new Set());
      return;
    }

    const lastIdx = steps.length - 1;
    steps.forEach((st, idx) => {
      const sid = st.id || `idx-${idx}`;
      const isSupersededDone = Boolean(st.done) && idx < lastIdx;
      if (isSupersededDone && !dismissedStepIds.has(sid) && !timers[sid]) {
        setFadingStepIds((prev) => {
          if (prev.has(sid)) return prev;
          const next = new Set(prev);
          next.add(sid);
          return next;
        });
        timers[sid] = setTimeout(() => {
          delete timers[sid];
          setDismissedStepIds((prev) => {
            if (prev.has(sid)) return prev;
            const next = new Set(prev);
            next.add(sid);
            return next;
          });
        }, 400);
      }
    });
  }, [steps, dismissedStepIds]);

  useEffect(() => {
    return () => {
      Object.values(fadeTimersRef.current).forEach((t) => clearTimeout(t));
      fadeTimersRef.current = {};
    };
  }, []);

  const hasAction = Boolean(pendingApproval || quotaInfo);
  const visibleSteps = (() => {
    if (!steps || steps.length === 0) {
      return [
        {
          id: 'ready-1',
          title: agentStatus === 'running' ? 'Bước 1 · Đang thực thi' : 'Sẵn sàng nhận lệnh',
          stamp: formatTime(remainingSec),
          desc:
            statusText ||
            'Kéo viền vòng tròn để di chuyển, bấm số để thu gọn hoặc mở rộng cửa sổ chính.',
          done: agentStatus !== 'running',
        },
      ];
    }
    const filtered = steps.filter((st, idx) => {
      const sid = st.id || `idx-${idx}`;
      return !dismissedStepIds.has(sid);
    });
    const pool = filtered.length > 0 ? filtered : steps.slice(-1);
    return pool.slice(hasAction ? -1 : -2);
  })();

  return (
    <div className={`lmb-root ${darkGlass ? 'lmb-dark' : 'lmb-light'} ${collapsed ? 'is-collapsed' : 'is-expanded'}`}>
      <div className={`lmb-widget ${collapsed ? 'is-collapsed' : 'lmb-outer-frame'} ${hasAction && !collapsed ? 'lmb-has-action' : ''} ${exiting ? 'lmb-exiting' : 'lmb-entering'}`}>
        {/* Top Organic Liquid-Glass Ring (drag outer rim, click center number to toggle card) */}
        <div className="lmb-ring-shell drag-region">
          <canvas
            ref={ringCanvasRef}
            className="lmb-ring-canvas"
            width={360}
            height={360}
          />
          <button
            type="button"
            className="lmb-ring-core no-drag"
            onClick={() => setCollapsed((c) => !c)}
            title={collapsed ? 'Bấm để hiện thẻ chi tiết' : 'Bấm để thu gọn thẻ · Kéo viền để di chuyển'}
          >
            <span className="lmb-timer-readout">{formatTime(remainingSec)}</span>
          </button>
        </div>

        {/* Ultra-Sheer Liquid Optics Card */}
        <div className={`lmb-card-wrapper ${collapsed ? 'is-collapsed' : ''}`}>
          <div
            ref={cardRef}
            className={`lmb-glass-card ${collapsed ? 'is-collapsed' : ''}`}
            onPointerMove={handleCardPointerMove}
          >
            <div className="lmb-card-top drag-region">
              <div className="lmb-card-title-wrap">
                <span className="lmb-card-title">{cardTitle}</span>
              </div>
              <div className="lmb-card-right no-drag">
                <span
                  className={`lmb-state-dot ${visualState === 'running' ? '' : visualState}`}
                  title={statusTooltip}
                  aria-label={statusTooltip}
                />
                <div className="lmb-card-actions">
                  {canPause && (agentStatus === 'running' || agentStatus === 'paused_user') && (
                    <button
                      type="button"
                      className="lmb-icon-btn"
                      onClick={() => (agentStatus === 'paused_user' ? onResume?.() : onPause?.())}
                      title={agentStatus === 'paused_user' ? 'Tiếp tục chạy' : 'Tạm dừng'}
                    >
                      {agentStatus === 'paused_user' ? <Play size={10} fill="currentColor" /> : <Pause size={10} fill="currentColor" />}
                    </button>
                  )}
                  <button
                    type="button"
                    className="lmb-icon-btn"
                    onClick={() => setDarkGlass((d) => !d)}
                    title={darkGlass ? 'Chuyển sang kính sáng' : 'Chuyển sang kính tối'}
                  >
                    {darkGlass ? <Sun size={11} /> : <Moon size={11} />}
                  </button>
                  <button
                    type="button"
                    className="lmb-icon-btn"
                    onClick={onExpand}
                    title="Mở lại cửa sổ GlassAgent"
                  >
                    <Maximize2 size={11} />
                  </button>
                  <button
                    type="button"
                    className="lmb-icon-btn danger"
                    onClick={onStop}
                    title="Dừng ngay (Ctrl+Alt+K)"
                  >
                    <Square size={9} fill="currentColor" />
                  </button>
                </div>
              </div>
            </div>

            <div className="lmb-steps-list no-drag">
              {visibleSteps.map((st, idx) => {
                const sid = st.id || `idx-${idx}`;
                const isLast = idx === visibleSteps.length - 1;
                const isActiveStep = !st.done && isLast && visualState === 'running';
                const isFading = fadingStepIds.has(sid);
                return (
                  <div
                    key={sid}
                    className={`lmb-step-row ${isFading ? 'fading-out' : 'step-enter'} ${st.done ? 'done' : isActiveStep ? 'active' : ''}`}
                  >
                    <div className="lmb-step-head">
                      <div className="lmb-step-title">
                        <span>{st.title}</span>
                        {isActiveStep && <span className="lmb-step-live-dot" />}
                      </div>
                      {st.stamp && (
                        <span className="lmb-step-stamp">
                          {st.done ? '✓ ' : ''}
                          {st.stamp}
                        </span>
                      )}
                    </div>
                    {st.desc && <div className="lmb-step-desc">{st.desc}</div>}
                  </div>
                );
              })}
            </div>

            {pendingApproval && (
              <div className="lmb-approval-strip no-drag">
                <div className="lmb-approval-text">
                  <strong>Xin duyệt:</strong>{' '}
                  {pendingApproval.description || pendingApproval.action?.type || 'Thao tác cần xác nhận'}
                </div>
                <div className="lmb-approval-btns">
                  <button
                    type="button"
                    className="lmb-app-btn allow"
                    onClick={() => onDecision?.('allow_once')}
                  >
                    Cho phép
                  </button>
                  {pendingApproval.action?.type !== 'run_command' && pendingApproval.action?.type !== 'delete_file' && (
                    <button
                      type="button"
                      className="lmb-app-btn"
                      onClick={() => onDecision?.('allow_always')}
                    >
                      Luôn phép
                    </button>
                  )}
                  <button
                    type="button"
                    className="lmb-app-btn deny"
                    onClick={() => onDecision?.('deny')}
                  >
                    Từ chối
                  </button>
                </div>
              </div>
            )}

            {quotaInfo && !pendingApproval && (
              <div className="lmb-approval-strip no-drag">
                <div className="lmb-approval-text">
                  {quotaInfo.kind && quotaInfo.kind !== 'quota' ? quotaInfo.message : (
                    <>
                      <strong>Hết hạn mức {String(quotaInfo.provider || '').toUpperCase()}:</strong>{' '}
                      Đổi API key để chạy tiếp.
                    </>
                  )}
                </div>
                <div className="lmb-approval-btns">
                  <button type="button" className="lmb-app-btn" onClick={onExpand}>
                    <Settings size={11} /> Mở rộng
                  </button>
                  <button type="button" className="lmb-app-btn allow" onClick={onResumeQuota}>
                    <Play size={11} /> Tiếp tục
                  </button>
                </div>
              </div>
            )}

            <div className="lmb-wave-footer">
              <canvas
                ref={waveCanvasRef}
                className="lmb-wave-canvas"
                width={520}
                height={68}
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
