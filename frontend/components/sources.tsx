import type { Citation } from "@/lib/types";

export type OnShow = (citation: Citation) => void;

type Props = { citation: Citation; onShow: OnShow };

/** A yellow number. Clicking it shows the words in the PDF. */
export function SourceButton({ citation, onShow }: Props) {
  return (
    <button
      className="from-paper mx-0.5 rounded px-1.5 py-0.5 align-[0.08em] font-sans text-xs leading-none font-semibold transition-shadow hover:shadow-[0_0_0_3px_rgb(244_215_88/0.3)]"
      aria-label={`Show source ${citation.number} in the paper`}
      onClick={() => onShow(citation)}
    >
      {citation.number}
    </button>
  );
}

/** The yellow numbers after a sentence. */
export function Sources({ numbers, citations, onShow }: { numbers: number[]; citations: Citation[]; onShow: OnShow }) {
  return numbers.map((number) => {
    const citation = citations.find((one) => one.number === number);
    return citation && <SourceButton key={number} citation={citation} onShow={onShow} />;
  });
}

/** All sources with their quotes. */
export function SourceList({ citations, onShow }: { citations: Citation[]; onShow: OnShow }) {
  if (citations.length === 0) return null;
  return (
    <ol className="-mx-3 grid gap-1">
      {citations.map((citation) => (
        <li key={citation.number}>
          <button
            className="grid w-full grid-cols-[auto_minmax(0,1fr)] gap-x-3 rounded-xl px-3 py-2.5 text-left transition-colors hover:bg-raised"
            onClick={() => onShow(citation)}
          >
            <span className="from-paper mt-0.5 self-start rounded px-1.5 py-1 text-xs leading-none font-semibold">
              {citation.number}
            </span>
            <span className="text-sm text-soft">{place(citation)}</span>
            <q className="col-start-2 mt-0.5 line-clamp-3 font-serif leading-normal wrap-anywhere">{citation.quote}</q>
          </button>
        </li>
      ))}
    </ol>
  );
}

function place({ section, page_start, page_end }: Citation): string {
  const pages = page_start === page_end ? `page ${page_start}` : `pages ${page_start}–${page_end}`;
  return section ? `${section}, ${pages}` : `P${pages.slice(1)}`;
}
