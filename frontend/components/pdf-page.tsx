"use client";

import { type PDFDocumentProxy, type RenderTask, TextLayer } from "pdfjs-dist";
import { type CSSProperties, useEffect, useRef, useState } from "react";

import type { Mark } from "@/lib/find-quote";

const SHARPEST = 2; // drawing more points than this costs memory and is hard to see

type Props = {
  pdf: PDFDocumentProxy;
  number: number;
  size: { width: number; height: number };
  scale: number;
  view: HTMLElement | null; // the part that scrolls
  lit: boolean; // the paper gets brighter when a source is shown
  marks: Mark[] | undefined;
  onMark: (mark: HTMLElement) => void;
};

type Box = { left: number; top: number; width: number; height: number };
type Drawn = { marks?: Mark[]; boxes: Box[]; round: number }; // a new round draws the marks anew

/** One page: a picture, the yellow marks, and invisible text on top that can be selected. */
export function PdfPage({ pdf, number, size, scale, view, lit, marks, onMark }: Props) {
  const [near, setNear] = useState(false);
  const [textDivs, setTextDivs] = useState<HTMLElement[] | null>(null);
  const [drawn, setDrawn] = useState<Drawn>({ boxes: [], round: 0 });
  const page = useRef<HTMLDivElement>(null);
  const picture = useRef<HTMLCanvasElement>(null);
  const text = useRef<HTMLDivElement>(null);

  // Only pages close to what is being read are drawn. The others are empty sheets of the right size.
  useEffect(() => {
    if (!page.current) return;
    const watcher = new IntersectionObserver(([entry]) => setNear(entry.isIntersecting), {
      root: view,
      rootMargin: "100% 0px",
    });
    watcher.observe(page.current);
    return () => watcher.disconnect();
  }, [view]);

  useEffect(() => {
    if (!near) return;
    let stopped = false;
    let drawing: RenderTask | undefined;
    let layer: TextLayer | undefined;
    const container = text.current!;
    (async () => {
      const source = await pdf.getPage(number);
      const words = await source.getTextContent();
      if (stopped || !picture.current) return;
      const sharpness = Math.min(window.devicePixelRatio || 1, SHARPEST);
      const viewport = source.getViewport({ scale: scale * sharpness });
      picture.current.width = Math.floor(viewport.width);
      picture.current.height = Math.floor(viewport.height);
      drawing = source.render({ canvas: picture.current, viewport });
      layer = new TextLayer({
        textContentSource: words,
        container,
        viewport: source.getViewport({ scale }),
      });
      const { textDivs } = layer;
      // The marks need only the text, so they do not wait for the picture.
      await Promise.all([drawing.promise, layer.render().then(() => !stopped && setTextDivs(textDivs))]);
    })().catch(() => {}); // cancelled, or a damaged page that stays empty
    return () => {
      stopped = true;
      drawing?.cancel();
      layer?.cancel();
      container.replaceChildren();
      setTextDivs(null);
    };
  }, [pdf, number, scale, near]);

  // Ask the browser where the marked letters are.
  useEffect(() => {
    if (!textDivs || !marks?.length || !page.current) return setDrawn(({ round }) => ({ boxes: [], round }));
    const corner = page.current.getBoundingClientRect();
    const found: Box[] = [];
    for (const { piece, start, end } of marks) {
      const letters = textDivs[piece]?.firstChild;
      if (!letters) continue;
      const range = document.createRange();
      range.setStart(letters, Math.min(start, letters.textContent!.length));
      range.setEnd(letters, Math.min(end, letters.textContent!.length));
      const { left, top, width, height } = range.getBoundingClientRect();
      if (width > 0) join(found, { left: left - corner.left, top: top - corner.top, width, height });
    }
    setDrawn(({ round }) => ({ marks, boxes: found, round: round + 1 }));
  }, [textDivs, marks]);

  // The pen draws a source once, not again after every zoom.
  const penFinished = useRef<Mark[]>(undefined);

  const firstMark = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    // Not for boxes of the citation before this one, which are still there for a moment.
    if (drawn.marks === marks && drawn.boxes.length && firstMark.current) onMark(firstMark.current);
  }, [drawn, marks, onMark]);

  return (
    <div
      ref={page}
      data-page={number}
      className={`relative scroll-mt-4 rounded-xs bg-white transition-[filter,box-shadow] duration-600 ${
        lit ? "shadow-[0_0_90px_rgb(241_239_232/0.13)]" : "brightness-90"
      }`}
      style={{ width: size.width * scale, height: size.height * scale, "--total-scale-factor": scale } as CSSProperties}
    >
      {near && <canvas ref={picture} role="img" aria-label={`Page ${number}`} className="absolute inset-0 size-full" />}
      {drawn.boxes.map((box, index) => (
        <span
          key={`${drawn.round}-${index}`}
          ref={index === 0 ? firstMark : undefined}
          aria-hidden
          className={`absolute rounded-xs bg-highlight mix-blend-multiply ${penFinished.current === drawn.marks ? "" : "pen"}`}
          style={{ ...box, animationDelay: `${index * 0.35}s` }}
          onAnimationEnd={index === drawn.boxes.length - 1 ? () => (penFinished.current = drawn.marks) : undefined}
        />
      ))}
      <div ref={text} className="pdf-text" />
    </div>
  );
}

/** Add a box. If it continues the line of the box before it, make that one longer, so there are no gaps. */
function join(boxes: Box[], next: Box) {
  const last = boxes.at(-1);
  const gap = last ? next.left - (last.left + last.width) : Infinity;
  const sameLine = last && Math.abs(next.top + next.height / 2 - (last.top + last.height / 2)) < last.height * 0.6;
  if (!last || !sameLine || gap < -last.height || gap > last.height * 1.5) {
    boxes.push(next);
    return;
  }
  const bottom = Math.max(last.top + last.height, next.top + next.height);
  last.width = Math.max(last.width, next.left + next.width - last.left);
  last.top = Math.min(last.top, next.top);
  last.height = bottom - last.top;
}
