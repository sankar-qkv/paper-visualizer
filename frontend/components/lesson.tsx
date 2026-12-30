import type { ReactNode } from "react";

import { Art } from "@/components/art";
import { Formula } from "@/components/formula";
import { type OnShow, SourceList, Sources } from "@/components/sources";
import { type Kind, kindFor } from "@/lib/art";
import type { Citation, LessonPart, LessonText } from "@/lib/types";

/** What comes from the paper has a yellow number. Everything else is labelled as general knowledge. */
export function LessonView({ lesson, onShow, animation }: { lesson: LessonText; onShow: OnShow; animation: ReactNode }) {
  const { citations } = lesson;
  const part = (one: LessonPart) => <Part part={one} citations={citations} onShow={onShow} />;
  const drawings = drawingsFor(lesson.steps);
  return (
    <>
      <p className="-mt-2 font-serif text-xl leading-relaxed">{part(lesson.idea)}</p>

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
        <ol>
          {lesson.steps.map((step, index) => (
            <li key={index} className="group relative pb-6 pl-10 last:pb-0">
              <span aria-hidden className="absolute top-7 bottom-0 left-3.25 w-px bg-edge group-last:hidden" />
              <span aria-hidden className="absolute top-0 left-0 grid size-6.5 place-items-center rounded-full bg-raised text-sm font-semibold">
                {index + 1}
              </span>
              <h4 className="font-semibold">{step.title}</h4>
              {step.parts.map((one, place) => (
                <p key={place} className="mt-1.5">{part(one)}</p>
              ))}
              {drawings[index] && (
                <Art
                  seed={step.title}
                  kind={drawings[index]}
                  part="0 80 640 200"
                  fit="contain"
                  className="mt-3 h-24 w-full rounded-lg bg-room"
                />
              )}
            </li>
          ))}
        </ol>
      </Section>

      {lesson.formulas.length > 0 && (
        <Section title={lesson.formulas.length === 1 ? "The formula" : "The formulas"}>
          <div className="grid grid-cols-1 gap-5">
            {lesson.formulas.map((formula, index) => (
              <div key={index}>
                <div className="rounded-xl bg-room px-4 py-3"><Formula latex={formula.latex} big /></div>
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
          <div className="divide-y divide-line border-y border-line">
            {lesson.questions.map(({ question, answer }, index) => (
              <details key={index} className="py-3">
                <summary className="cursor-pointer font-medium transition-colors hover:text-link">{question}</summary>
                <p className="mt-2 text-soft">{answer}</p>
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

/** A drawing for each step that clearly has one, and never the same kind twice in a lesson. */
function drawingsFor(steps: LessonText["steps"]): (Kind | null)[] {
  const used = new Set<Kind>();
  return steps.map(({ title, parts }) => {
    const kind = kindFor([title, ...parts.map((one) => one.text)].join(" "));
    if (!kind || used.has(kind)) return null;
    used.add(kind);
    return kind;
  });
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
    <span className="border-b border-dotted border-soft font-sans text-xs font-normal whitespace-nowrap text-soft">
      General knowledge
    </span>
  );
}

function Section({ title, background, children }: { title: string; background?: boolean; children: ReactNode }) {
  return (
    <section className="leading-relaxed wrap-anywhere">
      <h3 className="mb-2 flex flex-wrap items-center gap-2 text-[1.35rem]">
        {title} {background && <Background />}
      </h3>
      {children}
    </section>
  );
}
