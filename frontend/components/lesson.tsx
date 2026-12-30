import type { ReactNode } from "react";

import { Formula } from "@/components/formula";
import { type OnShow, SourceList, Sources } from "@/components/sources";
import type { Citation, LessonPart, LessonText } from "@/lib/types";

/** What comes from the paper has a yellow number. Everything else is labelled as general knowledge. */
export function LessonView({ lesson, onShow, animation }: { lesson: LessonText; onShow: OnShow; animation: ReactNode }) {
  const { citations } = lesson;
  const part = (one: LessonPart) => <Part part={one} citations={citations} onShow={onShow} />;
  return (
    <>
      <p className="font-serif text-lg leading-relaxed">{part(lesson.idea)}</p>

      {animation}

      {lesson.know_first.length > 0 && (
        <Section title="Know this first">
          <ul className="grid list-disc gap-2 pl-5 marker:text-soft">
            {lesson.know_first.map((one, index) => (
              <li key={index}>{part(one)}</li>
            ))}
          </ul>
        </Section>
      )}

      <Section title="Step by step">
        <ol className="grid gap-5">
          {lesson.steps.map((step, index) => (
            <li key={index}>
              <h4 className="font-medium">
                {index + 1}. {step.title}
              </h4>
              {step.parts.map((one, place) => (
                <p key={place} className="mt-1.5">{part(one)}</p>
              ))}
            </li>
          ))}
        </ol>
      </Section>

      {lesson.formulas.length > 0 && (
        <Section title={lesson.formulas.length === 1 ? "The formula" : "The formulas"}>
          <div className="grid grid-cols-1 gap-5">
            {lesson.formulas.map((formula, index) => (
              <div key={index}>
                <div className="rounded-lg bg-page px-4 py-3"><Formula latex={formula.latex} big /></div>
                <p className="mt-2">
                  {formula.meaning} <Sources numbers={formula.citations} citations={citations} onShow={onShow} />
                </p>
                <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1">
                  {formula.symbols.map(({ symbol, meaning }) => (
                    <div key={symbol} className="contents">
                      <dt><Formula latex={symbol.replace(/^\$+|\$+$/g, "")} /></dt>
                      <dd>{meaning}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            ))}
          </div>
          <p className="mt-3 text-sm text-soft">Written by AI, so compare it with the paper.</p>
        </Section>
      )}

      {lesson.example && (
        <Section title="A small example" background>
          <p className="whitespace-pre-wrap">{lesson.example}</p>
        </Section>
      )}
      {lesson.common_mistake && (
        <Section title="A common mistake" background>
          <p className="whitespace-pre-wrap">{lesson.common_mistake}</p>
        </Section>
      )}
      {lesson.questions.length > 0 && (
        <Section title="Test yourself" background>
          <div className="grid gap-2">
            {lesson.questions.map(({ question, answer }, index) => (
              <details key={index} className="rounded-lg border border-line px-4 py-3">
                <summary className="cursor-pointer font-medium">{question}</summary>
                <p className="mt-2">{answer}</p>
              </details>
            ))}
          </div>
        </Section>
      )}
      {citations.length > 0 && (
        <Section title="From the paper"><SourceList citations={citations} onShow={onShow} /></Section>
      )}
    </>
  );
}

function Part({ part, citations, onShow }: { part: LessonPart; citations: Citation[]; onShow: OnShow }) {
  return (
    <>
      {part.text}{" "}
      {part.source === "paper" ? <Sources numbers={part.citations} citations={citations} onShow={onShow} /> : <Background />}
    </>
  );
}

function Background() {
  return (
    <span className="rounded border border-line px-1.5 py-px font-sans text-xs font-normal whitespace-nowrap text-soft">
      General knowledge
    </span>
  );
}

function Section({ title, background, children }: { title: string; background?: boolean; children: ReactNode }) {
  return (
    <section className="leading-relaxed wrap-anywhere">
      <h3 className="mb-2 flex flex-wrap items-center gap-2 font-serif text-xl">
        {title} {background && <Background />}
      </h3>
      {children}
    </section>
  );
}
