import type { Citation, Message } from "@/lib/types";

/** One question or answer. The text is never treated as HTML, so nothing from a paper can run as code. */
export function MessageView({ message, onShow }: { message: Message; onShow: (citation: Citation) => void }) {
  if (message.role === "user") {
    return (
      <div className="ml-8 justify-self-end">
        <p className="rounded-xl bg-page px-4 py-2.5 whitespace-pre-wrap wrap-anywhere">{message.content}</p>
        {message.searched_for && (
          <p className="mt-1 px-4 text-sm text-soft wrap-anywhere">Understood as: {message.searched_for}</p>
        )}
      </div>
    );
  }
  return (
    <article className="min-w-0">
      <p className={`leading-relaxed whitespace-pre-wrap wrap-anywhere ${message.insufficient_evidence ? "text-soft" : ""}`}>
        {message.content.split(/(\[\d+\])/).map((piece, index) => {
          const citation = message.citations.find((one) => piece === `[${one.number}]`);
          if (!citation) return piece;
          return (
            <button
              key={index}
              className="mx-0.5 rounded bg-highlight px-1.5 text-sm font-medium hover:brightness-95"
              aria-label={`Show source ${citation.number} in the paper`}
              onClick={() => onShow(citation)}
            >
              {citation.number}
            </button>
          );
        })}
      </p>
      {message.citations.length > 0 && (
        <ol className="mt-4 grid gap-2">
          {message.citations.map((citation) => (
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
      )}
    </article>
  );
}

function place({ section, page_start, page_end }: Citation): string {
  const pages = page_start === page_end ? `page ${page_start}` : `pages ${page_start}–${page_end}`;
  return section ? `${section}, ${pages}` : `P${pages.slice(1)}`;
}
