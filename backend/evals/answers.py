"""Are the answers right, and does the app admit it when a paper has no answer?   python -m evals.answers

This uses the real Gemini with your key: one request for each question, so about 30 of your free daily limit.
The papers are public. Read evals/results/answers.json afterwards: a pattern cannot judge everything.
"""

import json
import re
import statistics
import time
import uuid
from pathlib import Path

from evals.questions import ANSWERED, UNANSWERED
from evals.services import add_papers, empty_papermotion

RESULTS = Path(__file__).parent / "results" / "answers.json"
PER_PAPER = 7  # questions with an answer, for each paper
IN_TOTAL = 20
MOST_REQUESTS = 36  # the app repeats a request once if Gemini is busy. Never go far above the plan.
PAUSE = 5  # seconds. The free limit is also counted per minute.


def main() -> None:
    with empty_papermotion():
        measure(*add_papers())


def questions() -> list[tuple[str, str, str | None]]:
    """(paper, question, what a right answer contains). None: the paper has no answer."""
    chosen = [
        (paper, question, pattern)
        for paper, items in ANSWERED.items()
        for question, _, pattern in [item for item in items if item[2]][:PER_PAPER]
    ]
    return chosen[:IN_TOTAL] + [(paper, question, None) for paper, items in UNANSWERED.items() for question in items]


def measure(user: str, documents: dict[str, str]) -> None:
    from app import llm
    from app.answers import answer_question
    from app.database import SessionLocal
    from app.documents import ANSWER_CHUNKS
    from app.search import search_paper

    sent, tokens = [], []
    llm.client.event_hooks = {"request": [sent.append], "response": [lambda reply: tokens.append(_tokens(reply))]}
    results = []
    with SessionLocal() as db:
        for paper, question, pattern in questions():
            if len(sent) >= MOST_REQUESTS:
                print("Stopped: too many requests")
                break
            chunks = search_paper(db, uuid.UUID(user), uuid.UUID(documents[paper]), question, ANSWER_CHUNKS)
            before, started = len(sent), time.perf_counter()
            result = {"paper": paper, "question": question, "has_answer": pattern is not None}
            try:
                reply = answer_question(question, chunks)
            except llm.LlmUnavailable as error:
                result["outcome"] = f"no reply: {error}"
            else:
                result |= {"answer": reply.answer, "quotes": [c.quote for c in reply.citations]}
                if reply.insufficient_evidence:
                    result["outcome"] = "says it is not in the paper"
                else:
                    fits = pattern and re.search(pattern, reply.answer, re.IGNORECASE)
                    result["outcome"] = "right" if fits else "check by hand"
            result |= {"seconds": round(time.perf_counter() - started, 1), "requests": len(sent) - before}
            results.append(result)
            print(f"{result['seconds']:5.1f}s  {result['outcome']:28}  {question}", flush=True)
            time.sleep(PAUSE)

    RESULTS.parent.mkdir(exist_ok=True)
    RESULTS.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    answered = [r for r in results if r["has_answer"]]
    print(f"\n{len(sent)} requests to Gemini")
    print("Right:", sum(r["outcome"] == "right" for r in answered), "of", len(answered))
    honest = [r for r in results if not r["has_answer"]]
    print("Admitted it is not in the paper:", sum("not in" in r["outcome"] for r in honest), "of", len(honest))
    print("Gemini's normal time:", statistics.median(r["seconds"] for r in results), "s")
    read, written = zip(*(t for t in tokens if t)) if any(tokens) else ((0,), (0,))
    print("Normal tokens for one question:", round(statistics.median(read)), "read,", round(statistics.median(written)), "written")


def _tokens(reply) -> tuple[int, int] | None:
    reply.read()
    if reply.status_code != 200:
        return None
    usage = reply.json().get("usageMetadata", {})
    return usage.get("promptTokenCount", 0), usage.get("totalTokenCount", 0) - usage.get("promptTokenCount", 0)


if __name__ == "__main__":
    main()
