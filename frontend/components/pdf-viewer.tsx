"use client";

import * as pdfjs from "pdfjs-dist";
import type { PDFDocumentProxy, PDFPageProxy } from "pdfjs-dist";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { PdfPage } from "@/components/pdf-page";
import type { Target } from "@/components/workspace";
import { findQuote, type Mark } from "@/lib/find-quote";
import { pieces } from "@/lib/pdf-text";

pdfjs.GlobalWorkerOptions.workerSrc = "/pdfjs/pdf.worker.min.mjs"; // see scripts/copy-pdfjs.mjs

const ZOOMS = [0.5, 0.75, 1, 1.25, 1.5, 2, 3]; // 1 means: the page fills the width
const WIDEST = 900; // pixels, so a page is not huge on a large screen
const SPACE = 32;

type Size = { width: number; height: number };
type Shown = { target: Target; marks: Map<number, Mark[]> };

export function PdfViewer({ url, target }: { url: string; target: Target | null }) {
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [sizes, setSizes] = useState<Size[]>([]);
  const [failed, setFailed] = useState(false);
  const [width, setWidth] = useState(0);
  const [zoom, setZoom] = useState(ZOOMS.indexOf(1));
  const [current, setCurrent] = useState(1);
  const [shown, setShown] = useState<Shown | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [view, setView] = useState<HTMLDivElement | null>(null);
  const jumpedTo = useRef<Target | null>(null);

  useEffect(() => {
    let stopped = false;
    const loading = pdfjs.getDocument({
      url,
      cMapUrl: "/pdfjs/cmaps/",
      standardFontDataUrl: "/pdfjs/standard_fonts/",
      wasmUrl: "/pdfjs/wasm/",
      iccUrl: "/pdfjs/iccs/",
    });
    (async () => {
      const loaded = await loading.promise;
      const pages: PDFPageProxy[] = [];
      for (let number = 1; number <= loaded.numPages; number++) pages.push(await loaded.getPage(number));
      if (stopped) return;
      setSizes(pages.map((page) => page.getViewport({ scale: 1 })).map(({ width, height }) => ({ width, height })));
      setPdf(loaded);
    })().catch(() => !stopped && setFailed(true));
    return () => {
      stopped = true;
      loading.destroy();
    };
  }, [url]);

  useEffect(() => {
    if (!view) return;
    const watcher = new ResizeObserver(() => {
      if (view.clientWidth > 0) setWidth(view.clientWidth); // 0 means hidden, on a phone
    });
    watcher.observe(view);
    return () => watcher.disconnect();
  }, [view]);

  // Find the words of a new citation.
  useEffect(() => {
    if (!pdf || !target) return;
    let stopped = false;
    (async () => {
      const first = Math.max(1, Math.min(target.page_start, pdf.numPages));
      const last = Math.max(first, Math.min(target.page_end, pdf.numPages));
      const texts: string[][] = [];
      for (let number = first; number <= last; number++) texts.push(await pieces(await pdf.getPage(number)));
      if (stopped) return;
      const found = findQuote(target.quote, texts);
      setShown({ target, marks: new Map(found?.map((marks, index) => [first + index, marks] as const)) });
      setNote(found ? null : `The exact words could not be marked. They should be on page ${first}.`);
    })().catch(() => {
      if (!stopped) setNote(`The exact words could not be marked. They should be on page ${target.page_start}.`);
    });
    return () => {
      stopped = true;
    };
  }, [pdf, target]);

  const widest = Math.max(...sizes.map((size) => size.width), 1);
  const scale = width && sizes.length ? (Math.min(width - SPACE, WIDEST) / widest) * ZOOMS[zoom] : 0;

  // When the size changes, keep the place that is being read in the middle.
  const oldScale = useRef(0);
  useLayoutEffect(() => {
    if (!view || !scale) return;
    if (oldScale.current) {
      const half = { x: view.clientWidth / 2, y: view.clientHeight / 2 };
      const grown = scale / oldScale.current;
      view.scrollTop = (view.scrollTop + half.y) * grown - half.y;
      view.scrollLeft = (view.scrollLeft + half.x) * grown - half.x;
    }
    oldScale.current = scale;
  }, [scale, view]);

  // Go to the page of the citation. When the words are drawn, PdfPage tells us exactly where they are.
  const firstPage = shown ? ([...shown.marks].find(([, marks]) => marks.length)?.[0] ?? shown.target.page_start) : null;
  useEffect(() => {
    if (!scale || !shown || !view || jumpedTo.current === shown.target) return;
    jumpedTo.current = shown.target;
    view.querySelector(`[data-page="${firstPage}"]`)?.scrollIntoView({ block: "start" });
  }, [scale, shown, firstPage, view]);

  const centred = useRef<Target | null>(null);
  const showMark = useCallback(
    (mark: HTMLElement) => {
      if (!shown || centred.current === shown.target) return;
      centred.current = shown.target;
      mark.scrollIntoView({ block: "center" });
    },
    [shown],
  );

  function noticePage() {
    if (!view) return;
    const middle = view.scrollTop + view.clientHeight / 2;
    const pages = [...view.querySelectorAll<HTMLElement>("[data-page]")];
    const page = pages.findLast((one) => one.offsetTop <= middle) ?? pages[0];
    if (page) setCurrent(Number(page.dataset.page));
  }

  return (
    <div className="relative flex h-full flex-col">
      <div className="absolute bottom-5 left-1/2 z-10 flex -translate-x-1/2 items-center rounded-xl border border-edge bg-raised p-1 text-sm whitespace-nowrap shadow-[0_8px_30px_rgb(0_0_0/0.35)]">
        <span className="px-3 tabular-nums">{pdf ? `Page ${current} of ${pdf.numPages}` : "Opening the PDF…"}</span>
        <button
          className="button-quiet py-1 text-lg leading-none hover:bg-line"
          aria-label="Smaller"
          onClick={() => setZoom(zoom - 1)}
          disabled={!pdf || zoom === 0}
        >
          −
        </button>
        <button
          className="button-quiet py-1 text-lg leading-none hover:bg-line"
          aria-label="Larger"
          onClick={() => setZoom(zoom + 1)}
          disabled={!pdf || zoom === ZOOMS.length - 1}
        >
          +
        </button>
      </div>
      {note && <p role="status" className="shrink-0 bg-raised px-5 py-2.5 text-sm">{note}</p>}
      {failed && <p role="alert" className="p-6 text-wrong">The PDF could not be opened. Reload the page to try again.</p>}
      {/* tabIndex: so the arrow keys can scroll it */}
      <div
        ref={setView}
        className="relative min-h-0 flex-1 overflow-auto bg-[radial-gradient(45rem_40rem_at_50%_30%,--alpha(var(--color-glow)/55%),transparent_75%)] [overflow-anchor:none] focus-visible:-outline-offset-2"
        onScroll={noticePage}
        tabIndex={0}
        role="region"
        aria-label="Pages"
      >
        {pdf && scale > 0 && (
          <div className="mx-auto grid w-max gap-4 p-4 pb-20">
            {sizes.map((size, index) => (
              <PdfPage
                key={index}
                pdf={pdf}
                number={index + 1}
                size={size}
                scale={scale}
                view={view}
                lit={shown !== null}
                marks={shown?.marks.get(index + 1)}
                onMark={showMark}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
