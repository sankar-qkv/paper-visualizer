"use client";

import { useState } from "react";

import { Progress } from "@/components/progress";
import { type OnShow, Sources } from "@/components/sources";
import { request } from "@/lib/client";
import type { Analysis, AnalysisResult, Point } from "@/lib/types";
import { isWaiting } from "@/lib/use-lessons";
import { usePolling } from "@/lib/use-polling";

const PARTS = [
  ["In short", "summary"],
  ["The problem", "problem"],
  ["Main ideas", "main_ideas"],
  ["How it works", "method"],
  ["Results", "results"],
  ["Limits", "limitations"],
] as const;

type Props = { paperId: string; first: Analysis; onShow: OnShow; onExplain: (concept: string) => void };

export function OverviewPanel({ paperId, first, onShow, onExplain }: Props) {
  const [analysis, setAnalysis] = useState(first);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { status, result } = analysis;
  const waiting = isWaiting(status);
  const path = `documents/${paperId}/analysis`;

  usePolling(waiting, async () => {
    const answer = await request<Analysis>(path);
    if (answer.ok) setAnalysis(answer.data);
  });

  async function start() {
    setBusy(true);
    setError(null);
    const answer = await request<Analysis>(path, "POST");
    setBusy(false);
    if (answer.ok) setAnalysis(answer.data);
    else setError(answer.error);
  }

  return (
    <div className="grid grid-cols-1 gap-6 p-5">
      {status === "not_started" && (
        <div>
          <h2 className="text-xl">Get an overview of this paper</h2>
          <p className="mt-2 text-soft">
            The problem, the main ideas, the results and the concepts worth learning. For this, the whole text of the
            paper is sent to Gemini.
          </p>
          <button className="button mt-4" onClick={start} disabled={busy}>Make the overview</button>
        </div>
      )}
      {isWaiting(status) && (
        <Progress status={status} text="Reading the whole paper. This can take a minute…" />
      )}
      {status === "failed" && (
        <div>
          <p className="text-wrong">
            {result ? "The new overview could not be made." : "The overview could not be made."} {analysis.failure_reason}
          </p>
          <button className="button-quiet mt-3" onClick={start} disabled={busy}>Try again</button>
        </div>
      )}
      {error && <p role="alert" className="text-wrong">{error}</p>}
      {result && <Result result={result} onShow={onShow} onExplain={onExplain} />}
      {status === "succeeded" && (
        <button className="button-quiet justify-self-start" onClick={start} disabled={busy}>Make it again</button>
      )}
    </div>
  );
}

type ResultProps = { result: AnalysisResult; onShow: OnShow; onExplain: (concept: string) => void };

function Result({ result, onShow, onExplain }: ResultProps) {
  return (
    <>
      {PARTS.map(([title, part]) => (
        <PointList key={part} title={title} points={result[part]} result={result} onShow={onShow} />
      ))}
      {result.concepts.length > 0 && (
        <section>
          <h2 className="text-xl">Concepts to learn</h2>
          <ul className="mt-3 grid gap-3">
            {result.concepts.map((concept) => (
              <li key={concept.name} className="rounded-lg border border-line p-4">
                <h3 className="font-medium">{concept.name}</h3>
                <p className="mt-1 leading-relaxed wrap-anywhere">
                  {concept.explanation} <Sources numbers={concept.citations} citations={result.citations} onShow={onShow} />
                </p>
                <button
                  className="button-quiet mt-3"
                  aria-label={`Explain ${concept.name}`}
                  onClick={() => onExplain(concept.name)}
                >
                  Explain this
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

type ListProps = { title: string; points: Point[]; result: AnalysisResult; onShow: OnShow };

function PointList({ title, points, result, onShow }: ListProps) {
  if (points.length === 0) return null;
  return (
    <section>
      <h2 className="text-xl">{title}</h2>
      <ul className="mt-2 grid list-disc gap-2 pl-5 marker:text-soft">
        {points.map((point, index) => (
          <li key={index} className="leading-relaxed wrap-anywhere">
            {point.text} <Sources numbers={point.citations} citations={result.citations} onShow={onShow} />
          </li>
        ))}
      </ul>
    </section>
  );
}
