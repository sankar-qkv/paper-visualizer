import { type OnShow, SourceButton, SourceList } from "@/components/sources";
import type { Message } from "@/lib/types";

/** One question or answer. The text is never treated as HTML, so nothing from a paper can run as code. */
export function MessageView({ message, onShow }: { message: Message; onShow: OnShow }) {
  if (message.role === "user") {
    return (
      <div className="max-w-[85%] justify-self-end">
        <p className="rounded-2xl rounded-br-sm bg-raised px-4 py-2.5 whitespace-pre-wrap wrap-anywhere">{message.content}</p>
        {message.searched_for && (
          <p className="mt-1 px-4 text-sm text-soft wrap-anywhere">Understood as: {message.searched_for}</p>
        )}
      </div>
    );
  }
  return (
    <article className="grid min-w-0 gap-4">
      <p className={`leading-relaxed whitespace-pre-wrap wrap-anywhere ${message.insufficient_evidence ? "text-soft" : ""}`}>
        {message.content.split(/(\[\d+\])/).map((piece, index) => {
          const citation = message.citations.find((one) => piece === `[${one.number}]`);
          return citation ? <SourceButton key={index} citation={citation} onShow={onShow} /> : piece;
        })}
      </p>
      <SourceList citations={message.citations} onShow={onShow} />
    </article>
  );
}
