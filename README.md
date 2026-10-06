# Autonomous Research Agent with Human-in-the-Loop

An agent that plans web searches, gathers sources, judges its own evidence, and **stops to ask a human when it is not confident**, then writes a cited answer. Built with LangGraph, FastAPI, Streamlit, SQLite and LangSmith, and packaged with Docker.

## Overview

Give the agent a research question. It breaks the question into search queries, runs them, and has a "critic" score how trustworthy the evidence is. Then one of two things happens:

- **High confidence:** the agent writes the final answer with inline citations.
- **Low confidence:** the graph **pauses**, saves its full state, and waits. A human reviews the sources and either **approves** the result or **redirects** the agent with written feedback, which sends it back to re-plan its searches.

The pause is a real LangGraph `interrupt()` backed by a SQLite checkpoint. You can close the browser, restart the server, or restart the container, and the run is still waiting exactly where it stopped.
# Autonomous Research Agent with Human-in-the-Loop

An agent that plans web searches, gathers sources, judges its own evidence, and **stops to ask a human when it is not confident**, then writes a cited answer. Built with LangGraph, FastAPI, Streamlit, SQLite and LangSmith, and packaged with Docker.

## Overview

Give the agent a research question. It breaks the question into search queries, runs them, and has a "critic" score how trustworthy the evidence is. Then one of two things happens:

- **High confidence:** the agent writes the final answer with inline citations.
- **Low confidence:** the graph **pauses**, saves its full state, and waits. A human reviews the sources and either **approves** the result or **redirects** the agent with written feedback, which sends it back to re-plan its searches.

The pause is a real LangGraph `interrupt()` backed by a SQLite checkpoint. You can close the browser, restart the server, or restart the container, and the run is still waiting exactly where it stopped.

The project has two front ends over one service: a **FastAPI** API (`/run`, `/status/{run_id}`, `/approve/{run_id}`) and a **Streamlit** UI that is only an HTTP client of that API.

## Architecture

The system is split into four layers, each one only talking to the layer below it:

| Layer | Responsibility |
|---|---|
| **Streamlit UI** (`ui/`) | Pure HTTP client. Starts runs, polls status once a second, shows the review card and the answer. Imports nothing from the backend and holds no secrets. |
| **FastAPI service** (`src/research_agent/api/`) | Validates requests, starts runs on a bounded background thread pool so `POST /run` returns immediately, and maps errors to clean HTTP responses. |
| **Services** (`src/research_agent/services/`) | The `runner` is the only module that touches the graph and the database. It also handles tracing, token accounting, retention and the run history table. |
| **Research graph** (`src/research_agent/graph/`, `nodes/`) | The LangGraph state machine: planner, researcher, critic, human review, synthesizer. |

Design decisions worth knowing:

- **One id everywhere.** The API's `run_id` is the LangGraph `thread_id` and the primary key of the run history table. Any run can be resumed from its id alone.
- **The checkpoint is the source of truth.** Current node, visited nodes, confidence, sources, token usage and human decisions are read from the saved graph state. The `runs` table only adds what a checkpoint cannot hold: the history list, durations and trace links.
- **One process owns the database.** Only the API process touches `ara_database.db`, so SQLite in WAL mode is safe. Run it with a single worker.
- **Safe concurrency.** Resuming a run is an atomic compare-and-set (`awaiting_review` to `running`), so a double-click or two browser tabs can never resume the same run twice (the second gets HTTP 409).
- **Failures are resumable.** If a node fails or the server stops mid-run, the checkpoint still holds everything before that node, and `POST /retry/{run_id}` continues from there instead of starting over.

## Features

- **Autonomous research planning:** the planner turns a question into 3-5 targeted search queries. After a human redirect it re-plans using the previous queries and the reviewer's feedback.
- **Tavily web search:** every query runs as an advanced Tavily search. Results are de-duplicated by URL and ranked by relevance score.
- **Source quality evaluation:** a critic LLM scores the evidence (relevance, authority, recency, consistency and more) and returns a confidence value with its reasoning. Fewer than two sources always forces human review.
- **Human-in-the-loop interrupt:** low confidence pauses the graph with `interrupt()`. The reviewer sees the confidence, the critic's reasoning and the top sources, then approves or redirects.
- **SQLite persistence:** LangGraph checkpoints after every node, plus a run history table, in one file (`data/ara_database.db`). Includes retention rules: age limit, run cap and checkpoint compaction.
- **LangSmith observability:** one `research_run` trace per execution segment, grouped by `thread_id`, with traced LLM calls, Tavily searches, parser failures and explicit markers for the pause, the decision and the re-plan.
- **FastAPI API:** `/run`, `/status/{run_id}` and `/approve/{run_id}`, plus `/retry`, `/runs`, `/health`, Swagger docs, optional API-key auth and CORS allow-listing.
- **Streamlit UI:** live progress stepper, review card, tabbed answer view (answer, sources, run details), Markdown export, and a history sidebar with delete.
- **Docker:** one image, two services (`api` and `ui`), health checks, a named volume for the database, non-root containers, and model keys only inside the API container.

## Architecture Diagram

### System

```mermaid
flowchart LR
    user([User]) --> ui["Streamlit UI<br/>:8501"]
    ui -->|"HTTP, polls /status"| api["FastAPI<br/>:8000"]
    api --> runner["Runner and<br/>background workers"]
    runner --> lg["LangGraph<br/>research graph"]
    lg --> groq["Groq LLM"]
    lg --> tavily["Tavily search"]
    lg --> db[("SQLite<br/>checkpoints + run history")]
    runner --> db
    runner -.->|traces| smith["LangSmith"]
```

### Research graph

```mermaid
flowchart TD
    start([question]) --> planner
    planner --> researcher
    researcher --> critic
    critic -->|"confident"| synthesizer
    critic -->|"needs review"| review{{"human_review<br/>interrupt()"}}
    review -->|"approve"| synthesizer
    review -->|"redirect + feedback"| planner
    synthesizer --> done([cited answer])
```

## Tech Stack

| Area | Technology |
|---|---|
| Orchestration | [LangGraph](https://langchain-ai.github.io/langgraph/) (`StateGraph`, conditional routing, `interrupt()`) |
| LLM | [Groq](https://groq.com/) through `langchain-groq` (any Groq chat model; the example uses `openai/gpt-oss-120b`) |
| Web search | [Tavily](https://tavily.com/) |
| API | FastAPI, Uvicorn, Pydantic v2 |
| UI | Streamlit |
| Persistence | SQLite via `langgraph-checkpoint-sqlite` and the standard library |
| Observability | LangSmith |
| Packaging | [uv](https://docs.astral.sh/uv/), Docker and Docker Compose |
| Testing | pytest, FastAPI `TestClient`, httpx |

## Installation

**Prerequisites**

- Python 3.14 (the exact version is in `.python-version`)
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- A [Groq](https://console.groq.com/) API key and a [Tavily](https://app.tavily.com/) API key
- Optional: a [LangSmith](https://smith.langchain.com/) API key, and Docker Desktop for the Docker setup

**Steps**

```bash
git clone <your-repo-url>
cd autonomous-research-agent
uv sync
cp .env.example .env        # Windows PowerShell: copy .env.example .env
```

Then open `.env` and fill in at least `GROQ_API_KEY`, `GROQ_MODEL` and `TAVILY_API_KEY`.

## Environment Variables

Copy `.env.example` to `.env`. The API reads all of it. The UI only needs `API_BASE_URL` and `API_KEY`.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `GROQ_API_KEY` | yes | | Groq API key |
| `GROQ_MODEL` | yes | | Groq model name, e.g. `openai/gpt-oss-120b` |
| `TAVILY_API_KEY` | yes | | Tavily API key |
| `ARA_DB_PATH` | no | `data/ara_database.db` | SQLite file for checkpoints and run history |
| `ARA_RETENTION_DAYS` | no | `30` | Delete runs older than this |
| `ARA_MAX_RUNS` | no | `100` | Keep at most this many runs (runs waiting for review are never dropped by this rule) |
| `ARA_COMPACT_AFTER_DAYS` | no | `7` | Completed runs older than this keep only their final checkpoint |
| `LANGSMITH_TRACING` | no | `false` | Set to `true` to enable tracing |
| `LANGSMITH_API_KEY` | with tracing | | LangSmith API key |
| `LANGSMITH_PROJECT` | no | `autonomous-research-agent` | LangSmith project name |
| `LANGSMITH_ENDPOINT` | no | US endpoint | Only for EU accounts: `https://eu.api.smith.langchain.com` |
| `API_HOST` | no | `127.0.0.1` | Interface the API binds to |
| `API_PORT` | no | `8000` | API port |
| `API_CORS_ORIGINS` | no | `http://localhost:8501` | Comma-separated allowed origins (`*` is rejected) |
| `API_MAX_CONCURRENT_RUNS` | no | `2` | Research runs executing at once |
| `API_KEY` | no | off | When set, every endpoint except `/health` needs the `X-API-Key` header |
| `API_BASE_URL` | no | `http://127.0.0.1:8000` | Where Streamlit finds the API |
| `PYTHON_VERSION` | no | `3.14` | Docker build argument; match `.python-version` |

> Never commit `.env`. It is already excluded from the Docker image.

## Running Locally

The API and the UI are separate processes. Start the API first.

```bash
# Terminal 1: the API (single worker, on purpose)
uv run python -m research_agent.api

# Terminal 2: the UI
uv run streamlit run ui/app.py
```

- UI: http://localhost:8501
- API docs (Swagger): http://localhost:8000/docs
- Health check: http://localhost:8000/health

There is also a terminal-only demo that runs the graph directly with in-memory state:

```bash
uv run python main.py
```

## Running with Docker

One image, two services. Compose builds it once and starts `api` and `ui`.

```bash
cp .env.example .env         # then fill in your keys
docker compose up -d --build
docker compose ps            # both services should become "healthy"
```

- UI: http://localhost:8501
- API docs: http://localhost:8000/docs (published on `127.0.0.1` only)

What the setup does:

- The **`ara_data` volume** holds `ara_database.db`, so history and checkpoints survive `docker compose down`. `docker compose down -v` deletes them.
- Only the **`api` container** receives your `.env` (model, search and tracing keys). The `ui` container gets just `API_BASE_URL` and `API_KEY`.
- The `ui` container waits for the API's `/health` check before starting.
- Both containers run as a non-root user with all Linux capabilities dropped and `no-new-privileges`.

Useful commands:

```bash
docker compose logs -f api       # API logs
docker compose restart api       # a paused run survives this
docker compose up -d --build     # rebuild after code changes (seconds, dependencies are cached)
docker compose down              # stop, keep data
docker compose down -v           # stop and delete the database volume
```

> **Shared machine or server?** The UI port has no login. Anyone who can reach it can spend your Groq and Tavily quota. Bind it to localhost (`"127.0.0.1:8501:8501"` in `docker-compose.yml`), put authentication in front of it, or use an SSH tunnel. `API_KEY` protects the API port only.

## API Endpoints

Interactive docs are served at `/docs`. If `API_KEY` is set, send it as the `X-API-Key` header on every request except `/health`.

| Method | Path | Success | Description |
|---|---|---|---|
| `GET` | `/health` | 200 / 503 | Service, database and tracing status. Always public. |
| `POST` | `/run` | 202 | Body `{"question": "..."}`. Creates a run and starts it in the background. |
| `GET` | `/status/{run_id}` | 200 | Status, current node, visited nodes, confidence, whether human input is needed, sources, answer, token usage, trace links. |
| `POST` | `/approve/{run_id}` | 202 | Body `{"decision": "approve"}` or `{"decision": "redirect", "feedback": "..."}`. Resumes the paused graph from its checkpoint. |
| `POST` | `/retry/{run_id}` | 202 | Continues a failed run from its last checkpoint. |
| `GET` | `/runs` | 200 | Recent runs, newest first (`?limit=1..200`). |
| `DELETE` | `/runs/{run_id}` | 204 | Deletes a run and its checkpoints. |

**Run status values:** `running`, `awaiting_review`, `completed`, `failed`, `expired` (the saved state no longer exists).

**Errors** always have the same shape, `{"code": "...", "detail": "..."}`:

| Status | When |
|---|---|
| 404 | Unknown or malformed `run_id` |
| 409 | The run is in the wrong state: approving a run that is not paused, resuming it twice, deleting a running run |
| 422 | Invalid body: empty or too short question, unknown decision, `redirect` without `feedback` |
| 401 | Missing or wrong `X-API-Key` (only when `API_KEY` is set) |
| 500 | Unexpected server error, with no internal details leaked |

A failed run is **not** an HTTP error: `GET /status/{run_id}` returns 200 with `"status": "failed"` and the error message, so polling clients keep working.

## Human-in-the-Loop Example

```mermaid
sequenceDiagram
    participant U as User or UI
    participant A as API
    participant G as Graph and SQLite checkpoint
    U->>A: POST /run
    A-->>U: 202 run_id
    A->>G: start in background
    G->>G: planner, researcher, critic
    G-->>A: paused at human_review, state saved
    U->>A: GET /status/run_id
    A-->>U: awaiting_review, confidence 0.55
    U->>A: POST /approve/run_id (redirect + feedback)
    A->>G: resume from checkpoint
    G->>G: planner re-plans, researcher, critic
    G-->>A: confident, synthesizer writes the answer
    U->>A: GET /status/run_id
    A-->>U: completed, final_answer
```

### Step by step with curl

```bash
# 1. Start a run
curl -s -X POST http://localhost:8000/run \
  -H "Content-Type: application/json" \
  -d '{"question": "What are the major challenges of using AI in healthcare in 2026?"}'
# {"run_id":"ec10debfc673","thread_id":"ec10debfc673","status":"running","status_url":"/status/ec10debfc673"}

# 2. Poll until it pauses
curl -s http://localhost:8000/status/ec10debfc673
```

```jsonc
{
  "run_id": "ec10debfc673",
  "status": "awaiting_review",
  "requires_human_input": true,
  "current_node": "human_review",
  "visited_nodes": ["planner", "researcher", "critic"],
  "confidence": 0.55,
  "reasoning": "Few high-authority sources, and two sources disagree on cost figures.",
  "sources": [ { "title": "...", "url": "https://...", "score": 0.91 } ],
  "decisions": [],
  "error": null
  // ...plus durations, token usage, trace links and checkpoint info
}
```

```bash
# 3. Redirect with feedback (or send {"decision": "approve"})
curl -s -X POST http://localhost:8000/approve/ec10debfc673 \
  -H "Content-Type: application/json" \
  -d '{"decision": "redirect", "feedback": "Use peer-reviewed sources only"}'

# 4. Poll again. It may pause once more, or finish:
curl -s http://localhost:8000/status/ec10debfc673
```

After a redirect and a final approval, the visited path shows the whole story:

```
planner → researcher → critic → human_review → planner → researcher → critic → human_review → synthesizer
```

Both human decisions are stored in the run (`decisions`) with their feedback and timestamps. Approving a run twice returns `409`.

**PowerShell:** use `Invoke-RestMethod`, for example
`Invoke-RestMethod -Method Post -Uri http://localhost:8000/run -ContentType "application/json" -Body '{"question":"..."}'`.

**In the UI** the same flow is a review card with the critic's reasoning and top sources, a guidance box, and **Approve** / **Redirect** buttons. The stepper shows the run moving back to the planner after a redirect.

## LangSmith Observability

Tracing is optional and off by default. To turn it on, add this to `.env`:

```
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=<your key>
LANGSMITH_PROJECT=autonomous-research-agent
```

A run that pauses and resumes is several executions. Each one (**start**, **resume**, **retry**) becomes one root trace named `research_run`. All of them carry the same `thread_id`, so LangSmith's Threads view groups them into one end-to-end conversation, even if the server restarted in between.

```
research_run                      question, thread_id, model, timestamp, final status
└─ research_graph
   ├─ planner                     LLM call: model, tokens, latency
   │  └─ replan                   only after a redirect: feedback, old queries, new queries
   ├─ researcher
   │  └─ tavily_search (x N)      query, returned sources, latency, errors
   ├─ critic                      LLM call + parse_json_response (parser errors are separate runs)
   ├─ human_review
   │  └─ human_interrupt          why approval is required, confidence, path so far (pause only)
   └─ synthesizer                 LLM call: input sources, output, tokens
research_run (resume)
└─ human_review
   └─ human_decision              approve or redirect, with the feedback
```

| You want to see | Where |
|---|---|
| Whole run, node sequence | Root `research_run`: outputs include the `node_path` |
| Tokens and latency | Every LLM call and tool call; totals on the root |
| Errors | Failed LLM calls, Tavily failures, parse errors and graph exceptions are error runs |
| Pause and decision | `human_interrupt` and `human_decision` markers |
| Re-planning | The second `planner` run and its `replan` child |

The app also stores each LLM call's token usage in the graph state, so the **Tokens** metric and the **Run details** tab work without LangSmith.

**Troubleshooting:** if no traces show up, run `uv run python scripts/check_langsmith.py`. It checks your settings, authenticates, sends a test trace and looks for it in your project. Traces contain your questions and source excerpts, so do not use tracing with private data.

## Screenshots

Replace these with your own captures (store them in `docs/screenshots/`).

| | |
|---|---|
| **New research** with example questions | ![New research](docs/screenshots/01-new-research.png) |
| **Human review** card: confidence, critic reasoning, top sources, Approve / Redirect | ![Human review](docs/screenshots/02-human-review.png) |
| **Answer** with confidence, sources, duration and tokens | ![Answer](docs/screenshots/03-answer.png) |
| **Run details**: nodes visited, checkpoints, tokens by LLM call, decisions, trace links | ![Run details](docs/screenshots/04-run-details.png) |
| **LangSmith** trace of a run with a human pause | ![LangSmith trace](docs/screenshots/05-langsmith-trace.png) |
| **Swagger** API docs | ![API docs](docs/screenshots/06-api-docs.png) |

## Project Structure

```
autonomous-research-agent/
├── src/research_agent/
│   ├── graph/              # LangGraph: state, routing, graph builder
│   ├── nodes/              # planner, researcher, critic, human_review, synthesizer, prompts
│   ├── tools/              # Tavily search (traced)
│   ├── llm/                # Groq client
│   ├── services/
│   │   ├── runner.py       # the only module that touches the graph and the database
│   │   ├── run_store.py    # run history table (SQLite)
│   │   ├── database.py     # database path + SQLite checkpointer
│   │   ├── tracing.py      # LangSmith root traces and segments
│   │   ├── usage.py        # per-LLM-call token accounting
│   │   ├── maintenance.py  # retention: delete, cap, compact
│   │   ├── parsing.py      # JSON extraction from LLM output
│   │   └── errors.py
│   └── api/                # FastAPI: app, routes, schemas, settings, deps, background manager
├── ui/                     # Streamlit client
│   ├── app.py
│   ├── api_client.py       # the only way the UI talks to the backend
│   └── components/         # sidebar, progress stepper, review card, answer view, styles
├── tests/                  # 101 offline tests
├── scripts/
│   └── check_langsmith.py  # tracing diagnostics
├── data/                   # ara_database.db lives here (git-ignored)
├── main.py                 # terminal demo (in-memory state)
├── Dockerfile              # one image for both services
├── docker-compose.yml
├── .env.example
├── pyproject.toml
└── uv.lock
```

## Testing

```bash
uv run pytest -q
```

All 101 tests run **offline**: no Groq, Tavily or LangSmith account is needed. LangSmith is replaced by a stub client, the LLM by fakes, and the API is exercised through FastAPI's `TestClient`.

| Area | What is covered |
|---|---|
| Graph and routing | conditional routing, redirect back to the planner |
| Persistence | an interrupt and the human decisions surviving a "restart", one checkpoint per step, resuming a failed run from its failing node, compaction and deletion |
| API | every endpoint, 404 / 409 / 422 / 401 / 500 paths, double-approve, CORS allow-list, API-key auth, health check |
| Runner and store | status derivation, atomic claims, schema migration of old databases |
| Tracing | root trace metadata and nesting, pause recorded once, decision on resume, token counts, errors and abandoned runs |
| Retention | age limit, run cap that never drops paused runs, compaction |
| UI client | payloads, error mapping, unreachable API, progress stepper logic |

## Future Improvements

- **Cap redirect loops.** A reviewer can currently redirect indefinitely. Add a maximum number of re-plans per run.
- **Verify citations.** Check that every `[n]` in the answer maps to a real source and that the claim is supported, instead of trusting the synthesizer.
- **Per-source evaluation.** The critic returns one aggregate score. Scoring each source separately would make the review card much more informative.
- **Live updates.** Replace one-second polling with server-sent events or WebSockets.
- **Horizontal scaling.** Move run state out of process memory and SQLite into Postgres and a job queue, so several API workers can share the load.
- **Authentication and rate limiting.** Per-user login, quotas and request throttling for a public deployment, with HTTPS through a reverse proxy.
- **Evaluation suite.** LangSmith datasets and automated evals for planner and critic quality, run in CI.
- **Provider flexibility.** A model-provider switch (for example OpenRouter) behind the existing LLM client.
- **Search caching.** Cache Tavily results to cut cost and latency for repeated queries.
- **CI/CD.** Run the test suite and a Docker build on every push.
The project has two front ends over one service: a **FastAPI** API (`/run`, `/status/{run_id}`, `/approve/{run_id}`) and a **Streamlit** UI that is only an HTTP client of that API.

## Architecture

The system is split into four layers, each one only talking to the layer below it:

| Layer | Responsibility |
|---|---|
| **Streamlit UI** (`ui/`) | Pure HTTP client. Starts runs, polls status once a second, shows the review card and the answer. Imports nothing from the backend and holds no secrets. |
| **FastAPI service** (`src/research_agent/api/`) | Validates requests, starts runs on a bounded background thread pool so `POST /run` returns immediately, and maps errors to clean HTTP responses. |
| **Services** (`src/research_agent/services/`) | The `runner` is the only module that touches the graph and the database. It also handles tracing, token accounting, retention and the run history table. |
| **Research graph** (`src/research_agent/graph/`, `nodes/`) | The LangGraph state machine: planner, researcher, critic, human review, synthesizer. |

Design decisions worth knowing:

- **One id everywhere.** The API's `run_id` is the LangGraph `thread_id` and the primary key of the run history table. Any run can be resumed from its id alone.
- **The checkpoint is the source of truth.** Current node, visited nodes, confidence, sources, token usage and human decisions are read from the saved graph state. The `runs` table only adds what a checkpoint cannot hold: the history list, durations and trace links.
- **One process owns the database.** Only the API process touches `ara_database.db`, so SQLite in WAL mode is safe. Run it with a single worker.
- **Safe concurrency.** Resuming a run is an atomic compare-and-set (`awaiting_review` to `running`), so a double-click or two browser tabs can never resume the same run twice (the second gets HTTP 409).
- **Failures are resumable.** If a node fails or the server stops mid-run, the checkpoint still holds everything before that node, and `POST /retry/{run_id}` continues from there instead of starting over.

## Features

- **Autonomous research planning:** the planner turns a question into 3-5 targeted search queries. After a human redirect it re-plans using the previous queries and the reviewer's feedback.
- **Tavily web search:** every query runs as an advanced Tavily search. Results are de-duplicated by URL and ranked by relevance score.
- **Source quality evaluation:** a critic LLM scores the evidence (relevance, authority, recency, consistency and more) and returns a confidence value with its reasoning. Fewer than two sources always forces human review.
- **Human-in-the-loop interrupt:** low confidence pauses the graph with `interrupt()`. The reviewer sees the confidence, the critic's reasoning and the top sources, then approves or redirects.
- **SQLite persistence:** LangGraph checkpoints after every node, plus a run history table, in one file (`data/ara_database.db`). Includes retention rules: age limit, run cap and checkpoint compaction.
- **LangSmith observability:** one `research_run` trace per execution segment, grouped by `thread_id`, with traced LLM calls, Tavily searches, parser failures and explicit markers for the pause, the decision and the re-plan.
- **FastAPI API:** `/run`, `/status/{run_id}` and `/approve/{run_id}`, plus `/retry`, `/runs`, `/health`, Swagger docs, optional API-key auth and CORS allow-listing.
- **Streamlit UI:** live progress stepper, review card, tabbed answer view (answer, sources, run details), Markdown export, and a history sidebar with delete.
- **Docker:** one image, two services (`api` and `ui`), health checks, a named volume for the database, non-root containers, and model keys only inside the API container.

## Architecture Diagram

### System

```mermaid
flowchart LR
    user([User]) --> ui["Streamlit UI<br/>:8501"]
    ui -->|"HTTP, polls /status"| api["FastAPI<br/>:8000"]
    api --> runner["Runner and<br/>background workers"]
    runner --> lg["LangGraph<br/>research graph"]
    lg --> groq["Groq LLM"]
    lg --> tavily["Tavily search"]
    lg --> db[("SQLite<br/>checkpoints + run history")]
    runner --> db
    runner -.->|traces| smith["LangSmith"]
```

### Research graph

```mermaid
flowchart TD
    start([question]) --> planner
    planner --> researcher
    researcher --> critic
    critic -->|"confident"| synthesizer
    critic -->|"needs review"| review{{"human_review<br/>interrupt()"}}
    review -->|"approve"| synthesizer
    review -->|"redirect + feedback"| planner
    synthesizer --> done([cited answer])
```

## Tech Stack

| Area | Technology |
|---|---|
| Orchestration | [LangGraph](https://langchain-ai.github.io/langgraph/) (`StateGraph`, conditional routing, `interrupt()`) |
| LLM | [Groq](https://groq.com/) through `langchain-groq` (any Groq chat model; the example uses `openai/gpt-oss-120b`) |
| Web search | [Tavily](https://tavily.com/) |
| API | FastAPI, Uvicorn, Pydantic v2 |
| UI | Streamlit |
| Persistence | SQLite via `langgraph-checkpoint-sqlite` and the standard library |
| Observability | LangSmith |
| Packaging | [uv](https://docs.astral.sh/uv/), Docker and Docker Compose |
| Testing | pytest, FastAPI `TestClient`, httpx |

## Installation

**Prerequisites**

- Python 3.14 (the exact version is in `.python-version`)
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- A [Groq](https://console.groq.com/) API key and a [Tavily](https://app.tavily.com/) API key
- Optional: a [LangSmith](https://smith.langchain.com/) API key, and Docker Desktop for the Docker setup

**Steps**

```bash
git clone <your-repo-url>
cd autonomous-research-agent
uv sync
cp .env.example .env        # Windows PowerShell: copy .env.example .env
```

Then open `.env` and fill in at least `GROQ_API_KEY`, `GROQ_MODEL` and `TAVILY_API_KEY`.

## Environment Variables

Copy `.env.example` to `.env`. The API reads all of it. The UI only needs `API_BASE_URL` and `API_KEY`.

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `GROQ_API_KEY` | yes | | Groq API key |
| `GROQ_MODEL` | yes | | Groq model name, e.g. `openai/gpt-oss-120b` |
| `TAVILY_API_KEY` | yes | | Tavily API key |
| `ARA_DB_PATH` | no | `data/ara_database.db` | SQLite file for checkpoints and run history |
| `ARA_RETENTION_DAYS` | no | `30` | Delete runs older than this |
| `ARA_MAX_RUNS` | no | `100` | Keep at most this many runs (runs waiting for review are never dropped by this rule) |
| `ARA_COMPACT_AFTER_DAYS` | no | `7` | Completed runs older than this keep only their final checkpoint |
| `LANGSMITH_TRACING` | no | `false` | Set to `true` to enable tracing |
| `LANGSMITH_API_KEY` | with tracing | | LangSmith API key |
| `LANGSMITH_PROJECT` | no | `autonomous-research-agent` | LangSmith project name |
| `LANGSMITH_ENDPOINT` | no | US endpoint | Only for EU accounts: `https://eu.api.smith.langchain.com` |
| `API_HOST` | no | `127.0.0.1` | Interface the API binds to |
| `API_PORT` | no | `8000` | API port |
| `API_CORS_ORIGINS` | no | `http://localhost:8501` | Comma-separated allowed origins (`*` is rejected) |
| `API_MAX_CONCURRENT_RUNS` | no | `2` | Research runs executing at once |
| `API_KEY` | no | off | When set, every endpoint except `/health` needs the `X-API-Key` header |
| `API_BASE_URL` | no | `http://127.0.0.1:8000` | Where Streamlit finds the API |
| `PYTHON_VERSION` | no | `3.14` | Docker build argument; match `.python-version` |

> Never commit `.env`. It is already excluded from the Docker image.

## Running Locally

The API and the UI are separate processes. Start the API first.

```bash
# Terminal 1: the API (single worker, on purpose)
uv run python -m research_agent.api

# Terminal 2: the UI
uv run streamlit run ui/app.py
```

- UI: http://localhost:8501
- API docs (Swagger): http://localhost:8000/docs
- Health check: http://localhost:8000/health

There is also a terminal-only demo that runs the graph directly with in-memory state:

```bash
uv run python main.py
```

## Running with Docker

One image, two services. Compose builds it once and starts `api` and `ui`.

```bash
cp .env.example .env         # then fill in your keys
docker compose up -d --build
docker compose ps            # both services should become "healthy"
```

- UI: http://localhost:8501
- API docs: http://localhost:8000/docs (published on `127.0.0.1` only)

What the setup does:

- The **`ara_data` volume** holds `ara_database.db`, so history and checkpoints survive `docker compose down`. `docker compose down -v` deletes them.
- Only the **`api` container** receives your `.env` (model, search and tracing keys). The `ui` container gets just `API_BASE_URL` and `API_KEY`.
- The `ui` container waits for the API's `/health` check before starting.
- Both containers run as a non-root user with all Linux capabilities dropped and `no-new-privileges`.

Useful commands:

```bash
docker compose logs -f api       # API logs
docker compose restart api       # a paused run survives this
docker compose up -d --build     # rebuild after code changes (seconds, dependencies are cached)
docker compose down              # stop, keep data
docker compose down -v           # stop and delete the database volume
```

> **Shared machine or server?** The UI port has no login. Anyone who can reach it can spend your Groq and Tavily quota. Bind it to localhost (`"127.0.0.1:8501:8501"` in `docker-compose.yml`), put authentication in front of it, or use an SSH tunnel. `API_KEY` protects the API port only.

## API Endpoints

Interactive docs are served at `/docs`. If `API_KEY` is set, send it as the `X-API-Key` header on every request except `/health`.

| Method | Path | Success | Description |
|---|---|---|---|
| `GET` | `/health` | 200 / 503 | Service, database and tracing status. Always public. |
| `POST` | `/run` | 202 | Body `{"question": "..."}`. Creates a run and starts it in the background. |
| `GET` | `/status/{run_id}` | 200 | Status, current node, visited nodes, confidence, whether human input is needed, sources, answer, token usage, trace links. |
| `POST` | `/approve/{run_id}` | 202 | Body `{"decision": "approve"}` or `{"decision": "redirect", "feedback": "..."}`. Resumes the paused graph from its checkpoint. |
| `POST` | `/retry/{run_id}` | 202 | Continues a failed run from its last checkpoint. |
| `GET` | `/runs` | 200 | Recent runs, newest first (`?limit=1..200`). |
| `DELETE` | `/runs/{run_id}` | 204 | Deletes a run and its checkpoints. |

**Run status values:** `running`, `awaiting_review`, `completed`, `failed`, `expired` (the saved state no longer exists).

**Errors** always have the same shape, `{"code": "...", "detail": "..."}`:

| Status | When |
|---|---|
| 404 | Unknown or malformed `run_id` |
| 409 | The run is in the wrong state: approving a run that is not paused, resuming it twice, deleting a running run |
| 422 | Invalid body: empty or too short question, unknown decision, `redirect` without `feedback` |
| 401 | Missing or wrong `X-API-Key` (only when `API_KEY` is set) |
| 500 | Unexpected server error, with no internal details leaked |

A failed run is **not** an HTTP error: `GET /status/{run_id}` returns 200 with `"status": "failed"` and the error message, so polling clients keep working.

## Human-in-the-Loop Example

```mermaid
sequenceDiagram
    participant U as User or UI
    participant A as API
    participant G as Graph and SQLite checkpoint
    U->>A: POST /run
    A-->>U: 202 run_id
    A->>G: start in background
    G->>G: planner, researcher, critic
    G-->>A: paused at human_review, state saved
    U->>A: GET /status/run_id
    A-->>U: awaiting_review, confidence 0.55
    U->>A: POST /approve/run_id (redirect + feedback)
    A->>G: resume from checkpoint
    G->>G: planner re-plans, researcher, critic
    G-->>A: confident, synthesizer writes the answer
    U->>A: GET /status/run_id
    A-->>U: completed, final_answer
```

### Step by step with curl

```bash
# 1. Start a run
curl -s -X POST http://localhost:8000/run \
  -H "Content-Type: application/json" \
  -d '{"question": "What are the major challenges of using AI in healthcare in 2026?"}'
# {"run_id":"ec10debfc673","thread_id":"ec10debfc673","status":"running","status_url":"/status/ec10debfc673"}

# 2. Poll until it pauses
curl -s http://localhost:8000/status/ec10debfc673
```

```jsonc
{
  "run_id": "ec10debfc673",
  "status": "awaiting_review",
  "requires_human_input": true,
  "current_node": "human_review",
  "visited_nodes": ["planner", "researcher", "critic"],
  "confidence": 0.55,
  "reasoning": "Few high-authority sources, and two sources disagree on cost figures.",
  "sources": [ { "title": "...", "url": "https://...", "score": 0.91 } ],
  "decisions": [],
  "error": null
  // ...plus durations, token usage, trace links and checkpoint info
}
```

```bash
# 3. Redirect with feedback (or send {"decision": "approve"})
curl -s -X POST http://localhost:8000/approve/ec10debfc673 \
  -H "Content-Type: application/json" \
  -d '{"decision": "redirect", "feedback": "Use peer-reviewed sources only"}'

# 4. Poll again. It may pause once more, or finish:
curl -s http://localhost:8000/status/ec10debfc673
```

After a redirect and a final approval, the visited path shows the whole story:

```
planner → researcher → critic → human_review → planner → researcher → critic → human_review → synthesizer
```

Both human decisions are stored in the run (`decisions`) with their feedback and timestamps. Approving a run twice returns `409`.

**PowerShell:** use `Invoke-RestMethod`, for example
`Invoke-RestMethod -Method Post -Uri http://localhost:8000/run -ContentType "application/json" -Body '{"question":"..."}'`.

**In the UI** the same flow is a review card with the critic's reasoning and top sources, a guidance box, and **Approve** / **Redirect** buttons. The stepper shows the run moving back to the planner after a redirect.

## LangSmith Observability

Tracing is optional and off by default. To turn it on, add this to `.env`:

```
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=<your key>
LANGSMITH_PROJECT=autonomous-research-agent
```

A run that pauses and resumes is several executions. Each one (**start**, **resume**, **retry**) becomes one root trace named `research_run`. All of them carry the same `thread_id`, so LangSmith's Threads view groups them into one end-to-end conversation, even if the server restarted in between.

```
research_run                      question, thread_id, model, timestamp, final status
└─ research_graph
   ├─ planner                     LLM call: model, tokens, latency
   │  └─ replan                   only after a redirect: feedback, old queries, new queries
   ├─ researcher
   │  └─ tavily_search (x N)      query, returned sources, latency, errors
   ├─ critic                      LLM call + parse_json_response (parser errors are separate runs)
   ├─ human_review
   │  └─ human_interrupt          why approval is required, confidence, path so far (pause only)
   └─ synthesizer                 LLM call: input sources, output, tokens
research_run (resume)
└─ human_review
   └─ human_decision              approve or redirect, with the feedback
```

| You want to see | Where |
|---|---|
| Whole run, node sequence | Root `research_run`: outputs include the `node_path` |
| Tokens and latency | Every LLM call and tool call; totals on the root |
| Errors | Failed LLM calls, Tavily failures, parse errors and graph exceptions are error runs |
| Pause and decision | `human_interrupt` and `human_decision` markers |
| Re-planning | The second `planner` run and its `replan` child |

The app also stores each LLM call's token usage in the graph state, so the **Tokens** metric and the **Run details** tab work without LangSmith.

**Troubleshooting:** if no traces show up, run `uv run python scripts/check_langsmith.py`. It checks your settings, authenticates, sends a test trace and looks for it in your project. Traces contain your questions and source excerpts, so do not use tracing with private data.

## Screenshots

Replace these with your own captures (store them in `docs/screenshots/`).

| | |
|---|---|
| **New research** with example questions | ![New research](docs/screenshots/01-new-research.png) |
| **Human review** card: confidence, critic reasoning, top sources, Approve / Redirect | ![Human review](docs/screenshots/02-human-review.png) |
| **Answer** with confidence, sources, duration and tokens | ![Answer](docs/screenshots/03-answer.png) |
| **Run details**: nodes visited, checkpoints, tokens by LLM call, decisions, trace links | ![Run details](docs/screenshots/04-run-details.png) |
| **LangSmith** trace of a run with a human pause | ![LangSmith trace](docs/screenshots/05-langsmith-trace.png) |
| **Swagger** API docs | ![API docs](docs/screenshots/06-api-docs.png) |

## Project Structure

```
autonomous-research-agent/
├── src/research_agent/
│   ├── graph/              # LangGraph: state, routing, graph builder
│   ├── nodes/              # planner, researcher, critic, human_review, synthesizer, prompts
│   ├── tools/              # Tavily search (traced)
│   ├── llm/                # Groq client
│   ├── services/
│   │   ├── runner.py       # the only module that touches the graph and the database
│   │   ├── run_store.py    # run history table (SQLite)
│   │   ├── database.py     # database path + SQLite checkpointer
│   │   ├── tracing.py      # LangSmith root traces and segments
│   │   ├── usage.py        # per-LLM-call token accounting
│   │   ├── maintenance.py  # retention: delete, cap, compact
│   │   ├── parsing.py      # JSON extraction from LLM output
│   │   └── errors.py
│   └── api/                # FastAPI: app, routes, schemas, settings, deps, background manager
├── ui/                     # Streamlit client
│   ├── app.py
│   ├── api_client.py       # the only way the UI talks to the backend
│   └── components/         # sidebar, progress stepper, review card, answer view, styles
├── tests/                  # 101 offline tests
├── scripts/
│   └── check_langsmith.py  # tracing diagnostics
├── data/                   # ara_database.db lives here (git-ignored)
├── main.py                 # terminal demo (in-memory state)
├── Dockerfile              # one image for both services
├── docker-compose.yml
├── .env.example
├── pyproject.toml
└── uv.lock
```

## Testing

```bash
uv run pytest -q
```

All 101 tests run **offline**: no Groq, Tavily or LangSmith account is needed. LangSmith is replaced by a stub client, the LLM by fakes, and the API is exercised through FastAPI's `TestClient`.

| Area | What is covered |
|---|---|
| Graph and routing | conditional routing, redirect back to the planner |
| Persistence | an interrupt and the human decisions surviving a "restart", one checkpoint per step, resuming a failed run from its failing node, compaction and deletion |
| API | every endpoint, 404 / 409 / 422 / 401 / 500 paths, double-approve, CORS allow-list, API-key auth, health check |
| Runner and store | status derivation, atomic claims, schema migration of old databases |
| Tracing | root trace metadata and nesting, pause recorded once, decision on resume, token counts, errors and abandoned runs |
| Retention | age limit, run cap that never drops paused runs, compaction |
| UI client | payloads, error mapping, unreachable API, progress stepper logic |

## Future Improvements

- **Cap redirect loops.** A reviewer can currently redirect indefinitely. Add a maximum number of re-plans per run.
- **Verify citations.** Check that every `[n]` in the answer maps to a real source and that the claim is supported, instead of trusting the synthesizer.
- **Per-source evaluation.** The critic returns one aggregate score. Scoring each source separately would make the review card much more informative.
- **Live updates.** Replace one-second polling with server-sent events or WebSockets.
- **Horizontal scaling.** Move run state out of process memory and SQLite into Postgres and a job queue, so several API workers can share the load.
- **Authentication and rate limiting.** Per-user login, quotas and request throttling for a public deployment, with HTTPS through a reverse proxy.
- **Evaluation suite.** LangSmith datasets and automated evals for planner and critic quality, run in CI.
- **Provider flexibility.** A model-provider switch (for example OpenRouter) behind the existing LLM client.
- **Search caching.** Cache Tavily results to cut cost and latency for repeated queries.
- **CI/CD.** Run the test suite and a Docker build on every push.