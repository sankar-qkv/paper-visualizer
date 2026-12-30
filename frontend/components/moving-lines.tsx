"use client";

import { type RefObject, useEffect, useRef } from "react";

const LINES = 26;

/** The lines of text leave the sheet of paper and begin to move. Fills the nearest positioned parent. */
export function MovingLines({ sheet }: { sheet: RefObject<HTMLElement | null> }) {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const picture = canvas.current!;
    const pen = picture.getContext("2d");
    if (!pen) return;
    const still = window.matchMedia("(prefers-reduced-motion: reduce)");
    const colours = getComputedStyle(document.documentElement);
    const normal = colours.getPropertyValue("--color-orchid");
    const accent = colours.getPropertyValue("--color-coral");
    let next = 0;

    function paint(now: number) {
      next = 0;
      const { width, height, left, top } = picture.getBoundingClientRect();
      if (width && sheet.current && pen) {
        const sharpness = Math.min(window.devicePixelRatio || 1, 2);
        const [w, h] = [Math.round(width * sharpness), Math.round(height * sharpness)];
        if (picture.width !== w || picture.height !== h) Object.assign(picture, { width: w, height: h });
        pen.setTransform(sharpness, 0, 0, sharpness, 0, 0);
        pen.clearRect(0, 0, width, height);

        const paper = sheet.current.getBoundingClientRect();
        const start = paper.right - left - 4;
        const gap = (Math.min(paper.height, height) - 50) / LINES;
        const time = still.matches ? 3 : now / 1000;
        for (let index = 0; index < LINES; index++) {
          const y = paper.top - top + 30 + index * gap;
          pen.beginPath();
          for (let x = start; x <= width + 8; x += 8) {
            const way = (x - start) / Math.max(1, width - start); // 0 at the paper, 1 at the edge of the window
            const free = way * way * (3 - 2 * way); // straight at the paper, then more and more free
            const spread = -height * 0.42 - (LINES / 2 - index) * gap * 0.9;
            const slow = (58 + index * 3.2) * Math.sin(way * 5.2 + index * 0.17 - time * 0.55);
            const fast = 18 * Math.sin(way * 13 + index * 0.4 + time * 0.8);
            pen.lineTo(x, y + free * (spread + slow + fast));
          }
          const isAccent = index % 5 === 2;
          pen.strokeStyle = isAccent ? accent : normal;
          pen.globalAlpha = isAccent ? 0.8 : 0.42;
          pen.lineWidth = isAccent ? 2 : 1.2;
          pen.stroke();
        }
      }
      if (!still.matches) ask();
    }

    function ask() {
      if (!next) next = requestAnimationFrame(paint);
    }

    ask();
    const watcher = new ResizeObserver(ask); // also on a phone, where the lines are hidden until it is turned
    watcher.observe(picture);
    still.addEventListener("change", ask);
    return () => {
      cancelAnimationFrame(next);
      watcher.disconnect();
      still.removeEventListener("change", ask);
    };
  }, [sheet]);

  return <canvas ref={canvas} aria-hidden className="absolute inset-0 -z-10 size-full max-md:hidden" />;
}
