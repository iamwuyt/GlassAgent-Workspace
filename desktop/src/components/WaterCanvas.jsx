import React, { useEffect, useRef } from 'react';

export default function WaterCanvas() {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let rafId = 0;
    let lastX = 0;
    let lastY = 0;
    let lastTime = 0;
    const ripples = [];

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.floor(window.innerWidth * dpr);
      canvas.height = Math.floor(window.innerHeight * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const spawnRipple = (x, y, strength = 1) => {
      if (y < window.innerHeight * 0.46) return;
      ripples.push({
        x,
        y,
        r: 4 * strength,
        maxR: (58 + Math.random() * 44) * strength,
        alpha: 0.44 * strength,
        speed: 1.45 + Math.random() * 0.65,
        squish: 0.3 + Math.random() * 0.08,
      });
      if (ripples.length > 42) ripples.shift();
    };

    const onMove = (e) => {
      const now = performance.now();
      const dx = e.clientX - lastX;
      const dy = e.clientY - lastY;
      if (Math.hypot(dx, dy) > 16 && now - lastTime > 32) {
        spawnRipple(e.clientX, e.clientY, 0.95);
        lastX = e.clientX;
        lastY = e.clientY;
        lastTime = now;
      }
    };

    const onDown = (e) => {
      spawnRipple(e.clientX, e.clientY, 1.45);
      setTimeout(() => spawnRipple(e.clientX, e.clientY, 1.1), 110);
    };

    const animate = () => {
      ctx.clearRect(0, 0, window.innerWidth, window.innerHeight);
      for (let i = ripples.length - 1; i >= 0; i -= 1) {
        const rp = ripples[i];
        rp.r += rp.speed;
        rp.alpha *= 0.968;
        if (rp.alpha < 0.012 || rp.r > rp.maxR) {
          ripples.splice(i, 1);
          continue;
        }
        ctx.save();
        ctx.translate(rp.x, rp.y);
        ctx.scale(1, rp.squish);
        ctx.beginPath();
        ctx.arc(0, 0, rp.r, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(255, 240, 224, ${rp.alpha.toFixed(3)})`;
        ctx.lineWidth = 1.6;
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(0, 0, rp.r * 0.62, 0, Math.PI * 2);
        ctx.strokeStyle = `rgba(180, 225, 255, ${(rp.alpha * 0.55).toFixed(3)})`;
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.restore();
      }
      rafId = requestAnimationFrame(animate);
    };

    resize();
    window.addEventListener('resize', resize);
    window.addEventListener('pointermove', onMove, { passive: true });
    window.addEventListener('pointerdown', onDown, { passive: true });
    rafId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener('resize', resize);
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerdown', onDown);
    };
  }, []);

  return <canvas id="waterCanvas" ref={canvasRef} aria-hidden="true" />;
}
