import { useEffect, useRef } from "react";

interface Props {
  active: boolean;
  seed: string;
  className?: string;
  bars?: number;
}

/** A lightweight spectrum that reacts to playback; no audio analysis or network needed. */
export function Visualizer({ active, seed, className = "", bars = 64 }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const context = element.getContext("2d");
    if (!context) return;
    let frame = 0;
    let energy = 0;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const hash = [...seed].reduce((value, char) => (value * 31 + char.charCodeAt(0)) >>> 0, 7);

    const resize = () => {
      const ratio = Math.min(2, window.devicePixelRatio || 1);
      element.width = Math.max(1, Math.floor(element.clientWidth * ratio));
      element.height = Math.max(1, Math.floor(element.clientHeight * ratio));
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
    };
    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(element);

    const draw = (now: number) => {
      const width = element.clientWidth;
      const height = element.clientHeight;
      context.clearRect(0, 0, width, height);
      const target = active ? 1 : 0;
      energy += (target - energy) * 0.06;
      const time = reduced ? hash % 1000 / 90 : now / 1000;
      const gap = 3;
      const barWidth = Math.max(1, (width - gap * (bars - 1)) / bars);
      const gradient = context.createLinearGradient(0, height, 0, 0);
      gradient.addColorStop(0, "rgba(82, 145, 240, 0.18)");
      gradient.addColorStop(0.45, "rgba(115, 150, 255, 0.72)");
      gradient.addColorStop(1, "rgba(190, 130, 255, 0.95)");
      context.fillStyle = gradient;
      context.shadowBlur = 14;
      context.shadowColor = "rgba(105, 145, 255, 0.45)";

      for (let index = 0; index < bars; index++) {
        const position = index / bars;
        const shaped = Math.sin(position * Math.PI) * 0.55 + 0.45;
        const wave =
          Math.sin(time * (1.4 + position * 2.2) + index * 0.52 + hash * 0.0001) * 0.5 +
          Math.sin(time * 0.42 + index * 1.31 + hash * 0.0007) * 0.32 +
          Math.sin(time * 3.1 + index * 0.13) * 0.18;
        const level = Math.max(0.03, shaped * (0.5 + wave * 0.5)) * energy + 0.012;
        const barHeight = Math.min(height, level * height);
        const x = index * (barWidth + gap);
        context.beginPath();
        context.roundRect(x, height - barHeight, barWidth, barHeight, Math.min(barWidth / 2, 3));
        context.fill();
      }
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [active, bars, seed]);

  return <canvas ref={canvas} aria-hidden="true" className={className} />;
}
