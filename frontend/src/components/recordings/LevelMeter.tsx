import { useEffect, useRef } from "react";

/** Animated bars from an AnalyserNode. Draws on canvas so it never re-renders React. */
export function LevelMeter({ analyser, active, color = "var(--record)" }: { analyser: AnalyserNode | null; active: boolean; color?: string }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const ctx = c.getContext("2d")!;
    const bars = 40;
    const levels = new Array(bars).fill(0);
    const data = new Uint8Array(analyser?.fftSize ?? 1024);
    let raf = 0;
    const resolved = getComputedStyle(c).getPropertyValue("color") || "#FF4D5E";
    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = c.clientWidth;
      const h = c.clientHeight;
      if (w < 80 || h < 8) {
        raf = requestAnimationFrame(draw);
        return;
      }
      if (c.width !== w * dpr) {
        c.width = w * dpr;
        c.height = h * dpr;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      let level = 0;
      if (analyser && active) {
        analyser.getByteTimeDomainData(data);
        let sum = 0;
        for (let i = 0; i < data.length; i++) {
          const v = (data[i] - 128) / 128;
          sum += v * v;
        }
        level = Math.min(1, Math.sqrt(sum / data.length) * 4);
      }
      levels.shift();
      levels.push(level);
      const gap = 4;
      const bw = (w - gap * (bars - 1)) / bars;
      ctx.fillStyle = resolved;
      levels.forEach((l, i) => {
        const bh = Math.max(4, l * h);
        const x = i * (bw + gap);
        const y = (h - bh) / 2;
        ctx.globalAlpha = 0.35 + 0.65 * (i / bars);
        ctx.beginPath();
        ctx.roundRect(x, y, bw, bh, Math.max(0, bw / 2));
        ctx.fill();
      });
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [analyser, active]);
  return <canvas ref={canvas} className="h-16 w-[min(448px,80vw)]" style={{ color }} aria-hidden />;
}
