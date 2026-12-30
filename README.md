# PaperMotion

**Ask a research paper a question, and see the exact sentence that answers it.**

PaperMotion reads a PDF or an arXiv paper, answers questions with checked quotes, teaches its
concepts step by step, and draws animations with [Manim](https://www.manim.community/).

**[Open the live demo](https://papermotion-cyan.vercel.app)** (press "Try the demo", no account needed) ·
[Watch the video (46 s)](assets/demo.mp4)

![A question is asked about a paper, and a click on the source highlights the quote in the PDF](assets/demo.gif)

## What it does

- **Answers with proof.** Every part of an answer has a quote. The app looks the quote up in the paper
  before you see it, and a click highlights it in the PDF.
- **Admits when it does not know.** If no passage supports an answer, it says so.
- **Teaches.** An overview of the paper, and lessons with steps and formulas. Whatever does not come from
  the paper is marked "General knowledge".
- **Animates.** Four ready animations with calculated numbers. For other concepts an LLM writes Manim
  code, which runs in a locked container.

## System design

### The main parts

```mermaid
flowchart LR
    B[Browser] -->|HttpOnly cookie| W[Next.js website]
    W -->|Bearer token| A[FastAPI]
    A --> P[(PostgreSQL<br/>data, jobs, limits)]
    A --> S[(S3 storage<br/>PDFs, videos)]
    A --> V[(Vectors<br/>Qdrant or pgvector)]
    A --> G[Gemini]
    J[Background jobs] --> P
    J --> S
    J --> V
    J --> G
    J --> M[Manim in a<br/>locked container]
```

The browser never sees the API token: the Next.js server keeps it in an HttpOnly cookie and passes
requests on. **PostgreSQL is the only source of truth.** The queue can be lost without losing work, and
the vectors can be built again from the stored text.

### One codebase, two ways to run

| | On a computer (Docker) | Online (Vercel and Supabase) |
|---|---|---|
| Background jobs | Celery workers with Redis | The website calls `/api/v1/work` after it has answered; a daily cron is the safety net |
| Vectors | Qdrant | pgvector, in the same database |
| Files | SeaweedFS | Supabase Storage (both speak S3) |
| New animations | Yes | No, serverless functions cannot start containers. The demo's videos must be made beforehand, on a computer |
| Cost | Your own computer | $0, on free plans |

This works because a job is a **row in PostgreSQL**, not a message in a queue. Celery and the serverless
route run the same job functions. `ONLINE` switches between the two.

### From a question to a checked answer

```mermaid
sequenceDiagram
    participant U as Reader
    participant A as API
    participant D as PostgreSQL + vectors
    participant G as Gemini
    U->>A: What is sliding window attention?
    A->>D: By meaning: 20 nearest chunks (bge-small embeddings)
    A->>D: By words: 20 best chunks (full-text search)
    A->>A: Join both lists (Reciprocal Rank Fusion), keep 8
    A->>G: Question + 8 numbered passages
    G-->>A: Draft: short parts, each with quotes
    A->>A: Look up every quote in its passage
    A-->>U: Only the parts with a real quote
```

The LLM's answer is treated as a **draft**. A quote may differ in spaces, capitals and quotation marks, but
not in words or numbers. Section and page come from the database, never from the model.

### Jobs that survive crashes

```mermaid
stateDiagram-v2
    [*] --> queued: saved
    queued --> running: claimed
    running --> succeeded
    running --> queued: retry, or lost
    running --> failed: gave up
    failed --> queued: the reader tries again
    succeeded --> [*]
```

- **Claims.** A worker locks the row and writes its start time. A worker that comes back late no longer
  matches that time, so it cannot overwrite newer work.
- **Signs of life.** A running job reports every 30 seconds. After 2 silent minutes, somebody else may take it.
- **Safe to repeat.** Running a job twice replaces the result and does not double it.
- **No held connections.** Database connections are released during slow work, such as waiting for the LLM.
- **Separate queues.** An animation takes minutes, so it never blocks the reading of papers.

### Running code written by an LLM

A PDF from a stranger can influence what the LLM writes, so its Manim code counts as hostile:

- The container has no network, a read-only file system, no privileges, a normal user, 2 GB of memory,
  2 processors and a time limit.
- It receives two input files and can only print a video. It never sees a password or the database.
- Code that crashes, or a picture with overlapping text, goes back to the LLM for repair, at most
  3 versions per video.

### Security and limits

- Passwords are hashed with Argon2. Only hashes of session tokens are stored.
- Every query for a paper checks its owner. Another person's paper looks like one that does not exist.
- The demo is one shared account, and a single check refuses every change it tries to make.
- Daily limits per person, and for everybody together, keep the free plans alive. One atomic SQL command
  counts, so parallel requests cannot slip past.
- Logs never contain questions, paper text, emails or tokens.

### Decisions and their price

| Decision | Why | Price |
|---|---|---|
| Removed the reranker | The search took 0.09 s instead of 1.4 s | The best passage is first less often (19 instead of 25 of 40) |
| Search by meaning **and** by words | Names and numbers need exact words | Two searches for each question |
| Jobs in PostgreSQL, Redis only as a messenger | Nothing is lost when Redis is | A background check looks for lost jobs |
| Own ONNX model runner instead of `fastembed` | The test build was 504 MB, and Vercel allows 500 | About 30 lines of our own to maintain |
| Exact vector search online | A paper has at most a few hundred chunks | Would need an index to search across many papers |
| Free LLM plan | Costs nothing | Daily limits, and not offered in the EEA, UK and Switzerland |

## Measurements

One laptop (Intel i5-13500H), three papers, 40 labelled questions, December 2026:

| What | Result |
|---|---|
| The right passage is among the 8 that the LLM reads | 38 of 40 |
| Right answers, when the paper has one | 20 of 20 |
| Admits that the paper has no answer | 10 of 10 |
| Median answer time, 10 people at once | 27.2 s before, **2.1 s** after removing the reranker |

These are small tests. The answers were checked before the reranker was removed. The answer times use a
stand-in LLM that always needs 1.5 seconds.

## Tests

- **262 backend tests**, for example for ownership, quote checks, lost jobs, limits and services that are down.
- **14 website unit tests**, for example for finding a quote in the PDF text.
- **2 browser journeys** with Playwright, one for each way to run. Each starts its own empty PaperMotion.

The backend tests use a separate test database and bucket. The journeys use temporary containers. Neither
touches your own papers.

## Run it on your computer

You need Python 3.11 or newer, Node.js 22, Docker and a free
[Gemini key](https://aistudio.google.com/apikey). The commands are for PowerShell.

```powershell
Copy-Item .env.example .env          # then replace every change_me
python -m venv venv
venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
docker compose up -d
docker pull manimcommunity/manim:v0.22.1
```

Then start each program in its own terminal:

```powershell
# API, from the folder backend
..\venv\Scripts\python.exe -m alembic upgrade head
..\venv\Scripts\python.exe -m uvicorn app.main:app --reload

# Worker for papers, overviews and lessons, from backend
..\venv\Scripts\python.exe -m celery -A app.worker worker --pool=solo -Q ingestion -n papers@%h

# Worker for animations, from backend
..\venv\Scripts\python.exe -m celery -A app.worker worker --pool=solo -Q rendering -n videos@%h

# Website, from the folder frontend
npm install
npm run dev
```

Open http://localhost:3000. Run the tests with `..\venv\Scripts\python.exe -m pytest` in `backend`, and with
`npm test` and `npm run test:journey` in `frontend`.

## Built with

Next.js, React, TypeScript, Tailwind CSS, PDF.js · FastAPI, SQLAlchemy, Alembic, Celery · PostgreSQL,
pgvector, Qdrant, Redis, S3 · Gemini, bge-small-en-v1.5 on ONNX Runtime · Manim, Docker, Playwright ·
Vercel, Supabase

The papers in the demo belong to their authors and are licensed
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): [Mistral 7B](https://arxiv.org/abs/2310.06825) and
[Chain-of-Thought Prompting](https://arxiv.org/abs/2201.11903). An LLM wrote the overviews and lessons.
