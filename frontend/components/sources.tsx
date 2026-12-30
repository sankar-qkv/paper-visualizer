import type { Citation } from "@/lib/types";

export type OnShow = (citation: Citation) => void;

type Props = { citation: Citation; onShow: OnShow };

/** A yellow number. Clicking it shows the words in the PDF. */
export function SourceButton({ citation, onShow }: Props) {
  return (
    <button
      className="mx-0.5 rounded bg-highlight px-1.5 text-sm font-medium hover:brightness-95"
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
    <ol className="grid gap-2">
      {citations.map((citation) => (
        <li key={citation.number}>
          <button
            className="w-full rounded-md border border-line px-3 py-2 text-left text-sm hover:border-soft"
            onClick={() => onShow(citation)}
          >
            <span className="font-medium">
              {citation.number}. {place(citation)}
            </span>
            <span className="mt-1 line-clamp-3 font-serif wrap-anywhere">
              <span className="from-paper">{citation.quote}</span>
            </span>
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
