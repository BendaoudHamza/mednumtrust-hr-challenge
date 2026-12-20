# MNT-RH Assistant

HR chatbot for MedNumTrust. Everything runs locally: PostgreSQL + pgvector, Ollama, and a FastAPI service.
Principle: **the LLM proposes, code checks.**

**Status:** step 4b. A router sends each question to SQL (`nl2sql/`), documents, both, a clarification or a refusal. Follow-ups are
rewritten from the session (`memory/`), preferences are kept per employee, and screened corrections teach new terms (`learning/`).
Questions about documents are answered from the document index (`rag/`), loaded from `ingestion/out/` by the `docs` service.
Row-level security per role (`db/access/`) limits what the generated SQL can read.
**Until the guardrails package validates SQL** (its step 2b), the default configuration refuses every SQL answer. To try it in
development, put `GUARDRAILS_REQUIRED=false` and `GUARDRAILS_IMPL=fallback` in `solution/.env`.

## Start

```bash
cd solution
docker compose up
```

No configuration is needed. The API is ready on <http://localhost:8000> as soon as the database is loaded.
The first start also builds the API image and downloads the Ollama image (3.5 GB) and the models (about 8 GB);
the API already answers meanwhile. Follow the download with `docker compose logs -f models`.

| Need | Command |
|---|---|
| Check the state | `curl http://localhost:8000/health` |
| No NVIDIA GPU | `docker compose -f docker-compose.yml -f docker-compose.cpu.yml up` |
| Rebuild after a code change | `docker compose up --build` |
| Stop, keep data and models | `docker compose down` |
| Stop and delete data **and models** | `docker compose down -v` |

Requirements: Docker with Compose v2.24 or later, about 25 GB of free disk and, for the GPU, an NVIDIA driver with 8 GB of VRAM.

## Services and ports

| Service | Role | Host port | Open to the network |
|---|---|---|---|
| `api` | `POST /chat`, `POST /feedback`, `GET /health` | 8000 | no, loopback only (the simulated SSO is no authentication) |
| `db` | PostgreSQL 16 + pgvector | 5433 | no, loopback only |
| `ollama` | Generation and embeddings | 11435 | no, loopback only |
| `dashboard` | Monitoring dashboard (Streamlit), read-only | 8501 | no, loopback only |
| `console` | React console (Carbon): chat demo and monitoring | 3000 | no, loopback only |
| `secrets` | One-shot: generates the passwords once, into three volumes | none | no |
| `migrate` | One-shot: loads the HRIS, applies migrations | none | no |
| `models` | One-shot: downloads and warms the models | none | no |
| `kb` | One-shot: builds the NL2SQL knowledge base when its sources change | none | no |

5433 and 11435 avoid clashing with a PostgreSQL or an Ollama already installed on the machine.

## Environment variables

All are optional. To change one, copy the root `.env.example` to `solution/.env` and edit it. `.env` is ignored by Git.

| Variable | Default | Use |
|---|---|---|
| `POSTGRES_PASSWORD` | generated | Database owner: `migrate`, `kb`, `docs`. Counts only when the database volume is created |
| `API_DB_PASSWORD` | generated | Login `mnt_api`: logs, feedback, preferences, document index. Reads no HR table |
| `QUERY_STAFF_PASSWORD` | generated | Login `mnt_query_staff`: runs the generated SQL of employees and managers, as `chatbot_ro` |
| `QUERY_HR_PASSWORD` | generated | Login `mnt_query_hr`: runs the generated SQL of HR, as `chatbot_hr` |
| `GUARD_LOADER_PASSWORD` | generated | Login `mnt_guard_loader`: reads the sensitive values once at startup, for the output guard |
| `DASHBOARD_DB_PASSWORD` | generated | Login `mnt_dashboard`: reads the views of schema `monitoring` only |
| `GUARDRAILS_REQUIRED` | `true` | `true`: everything is refused if the guardrails package is absent or broken |
| `GUARDRAILS_IMPL` | `package` | `fallback`: minimal checks. Ignored when the line above is `true` |
| `API_PORT`, `DB_PORT`, `OLLAMA_PORT`, `DASHBOARD_PORT` | 8000, 5433, 11435, 8501 | Host ports |
| `GENERATION_MODEL` | `qwen2.5:7b` | Answers and NL2SQL |
| `EMBEDDING_MODEL` | `bge-m3` | Multilingual embeddings |
| `RERANKER_MODEL` | `BAAI/bge-reranker-v2-m3` | Ranks the examples, on CPU |
| `OLLAMA_KEEP_ALIVE` | `24h` | Keeps the models in VRAM |
| `RAG_STRATEGY` | `section` | Chunking strategy the documents are answered from |
| `RAG_RERANK` | `0` | `1`: cross-encoder on document passages too (+6 s, no recall gain measured) |
| `OLLAMA_CONTEXT_LENGTH` | `8192` | Lower it if VRAM is short |

No password is written in any committed file. On the first start the one-shot service `secrets` (`core/secrets.py`)
takes each value from `.env` when it is set, otherwise generates a random one, and writes it to one of three volumes:
`secrets_admin` (the owner's password: `db`, `migrate`, `kb`, `docs`), `secrets_app` (the four logins of the API) and
`secrets_dashboard` (the dashboard's login only).
The API never mounts the admin volume. `docker compose down -v` removes the passwords together with the database.
`chatbot_ro` and `chatbot_hr` cannot log in: each query login can take only its own one (`SET ROLE`), checked at startup.
On the host (tests, benchmarks) give the full URLs: `ADMIN_DATABASE_URL`, `API_DATABASE_URL`, `QUERY_STAFF_DATABASE_URL`,
`QUERY_HR_DATABASE_URL`, `GUARD_LOADER_DATABASE_URL`, `DASHBOARD_DATABASE_URL`. There is no default; the database tests skip without them.

## Models

| Model | Use | Where |
|---|---|---|
| `qwen2.5:7b` | Generation, NL2SQL | `ollama` service, GPU |
| `bge-m3` | Embeddings | `ollama` service, GPU |
| `bge-reranker-v2-m3` | Ranking the examples | API container, CPU, weights in the `hf` volume |
| Tesseract `fra` | OCR of the scanned agreement | API image |
| `qwen2.5vl:7b` | Reading the image-only org chart, offline at ingestion | Developer machine only, never loaded at run time |

## How a start works

`scripts/load_postgres.py` drops the HRIS tables with `CASCADE`, which also destroys every view, grant and policy
built on them. `db/migrate.py` therefore runs on every `up`, in this order:

1. reload the HRIS;
2. create the extension, the roles and the `app` schema;
3. apply `db/persistent/*.sql` **once**: our own tables. They have no foreign key to the HRIS, so logs survive reloads;
4. apply `db/post_load/*.sql` **every time**: which tables `chatbot_ro` may read;
5. apply `db/access/*.sql` **every time**: views and row-level security. The folder may be missing;
6. check, last, that `employee_private`, `app_config` and our own tables are closed to `chatbot_ro`, that personal tables
   have row-level security, and that it can neither write nor change its identity.
   If not, everything since step 2 is rolled back and the API does not start.

## Guardrails

The code only calls `api/safety.py`. `/health` gives its state in `guardrails`:

| State | When |
|---|---|
| `yassir` | The `guardrails` package is in place |
| `fail_closed` | The package is broken, or absent while required: every request is refused |
| `fallback` | Minimal checks, for development: needs `GUARDRAILS_REQUIRED=false` |

If a guardrail raises an exception, that request is refused, not let through.

A package that needs extra libraries ships its own `requirements.txt` in its folder: the image build installs it.

## Code

| Path | Content |
|---|---|
| `core/config.py` | Shared settings, including the reference date 2026-12-01 |
| `api/contract.py` | Request and response models |
| `api/pipeline.py` | Question to answer: memory, input guard, preferences, follow-up, route, answer, output guard |
| `router/` | `route(message, user, history, prefs)`: rules, then the model, then a keyword rule |
| `memory/session.py` | Last 4 turns of this session and this employee; follow-up detection and checked rewriting |
| `memory/prefs.py` | Lasting preferences: language, length, format. Never rights |
| `rag/` | Document answers: `rag.load` (index from the ingestion JSONL), hybrid retrieval, grounded answer with checked citations |
| `learning/` | `handle_feedback` (anti-poisoning screen, scope, hash of rejections) and `get_learned_knowledge` |
| `api/safety.py` | Single door to the guardrails |
| `api/store.py` | Writes to `app.interactions` |
| `core/database.py` | Connections. `reader()` opens the read-only transaction of a user |
| `core/corpus.py` | The only files that may be indexed: `data/sharepoint` |
| `nl2sql/` | Question to SQL to answer. Entry point: `nl2sql.answer(question, user, lang, context)` |
| `nl2sql/data/` | Reviewed examples, rules, thresholds, benchmark questions |
| `db/` | Migration runner and SQL files (`db/monitoring/`: the views the dashboard reads) |
| `dashboard/` | Monitoring dashboard: `app.py` (navigation), `pages.py` (six pages), `data.py` (reads and figures) |
| `models/prepare.py` | Model download and warm-up |
| `tests/` | Tests. Those of the image are slow: `RUN_IMAGE_TESTS=1` |

**Reference date.** Use `core.config.REFERENCE_DATE` in Python and `app.reference_date()` in SQL, which is generated from it.
A test fails if a module reads the system clock. Log timestamps are the only exception.

## Monitoring

Every question is stored in `app.interactions`: rewritten question, route, retrieved chunks, SQL, latency, tokens,
guardrail decisions and internal failure. `app.interaction_log` adds the latest feedback.
SQL result rows are not stored, only their count; the answer text is, so treat this table as confidential.

```bash
docker compose exec db psql -U postgres -d mednumtrust -c "SELECT created_at, route, latency_ms, question FROM app.interaction_log ORDER BY created_at DESC LIMIT 10"
```

## Dashboard

**http://127.0.0.1:8501**. Started by `docker compose up` (service `dashboard`), loopback only, read-only.

Look: Carbon Design System g10 (`dashboard/.streamlit/config.toml`). IBM Plex Sans and Mono are bundled in `dashboard/static/` (SIL Open Font License, `IBM-Plex-OFL-LICENSE.txt`) and served by the app itself, so the page needs no internet. Charts use Carbon's categorical palette, and a series keeps the same color on every page.

| Page | What it shows |
|---|---|
| Overview | Status tags (guardrails mode, error rate, p95 against the 8 s target), requests, error rate and p50/p95 latency with their change since the first half of the period, requests and p95 over time, by role |
| Pipeline | Latency per stage (session, input guard, preferences, follow-up rewrite, router, SQL search, generation and execution, translation, retrieval, document generation, output guard), LLM calls and tokens per question |
| Routes & understanding | Route mix, clarifications and their reasons, follow-ups, recent question frames (intent, subject, period, missing piece, decided by, best passage score) |
| Security | Input guard refusals by category, neutralized inputs, SQL validator and access-check refusals, row-level security refusals, k-anonymity refusals, output guard findings |
| RAG | Document answers, abstentions, CRAG-lite retries and what they gave, top cited sources, archived and not-in-force documents |
| Learning | Feedback accepted, rejected or ignored with reasons, learned terms and their scope, stored preferences |

The sidebar holds the period (1 h, 24 h, 7 days, all; kept in the URL) and the auto-refresh (every 15 s).

The dashboard logs in as `mnt_dashboard`, which reads only the views of schema `monitoring`
(`db/monitoring/010_views.sql`): codes, counts and timings. It never sees an answer, a generated query, a correction,
an employee or session id, an HRIS table, `employee_private`, `app_config` or the sensitive values. The views give the
first 200 characters of each question; the dashboard passes them through `scan_output`, masks e-mails, IBANs and long
numbers again, removes markup and cuts them to 80 characters. `migrate.py` refuses to start the database if
`mnt_dashboard` can read anything else or if a monitoring view reads a table outside the logs.

## Console

**http://127.0.0.1:3000**. Started by `docker compose up` (service `console`), loopback only. A React app (Vite,
TypeScript, `@carbon/react`, `@carbon/charts-react`, theme g10) served by a small FastAPI server in the same container
(`console/`). IBM Plex is bundled in the build: the page loads nothing from the internet.

The shell is the one of our phase-1 web app. The Carbon header is AXA blue (#00008f, 4rem) with the white wordmark
"MNT-RH Assistant". Next to it are the event partners (AXA × Centrale Casablanca × SecDojo) and the event caption,
which is hidden below 800 px. On the right are a FR / EN toggle for the console's texts (French by default) and a
space switcher between Chat and Monitoring. A tab bar under the header lists the pages of the space, and one grey
footer line closes the page. Primary buttons, links and focus use the same blue. The partner logos are shown
unmodified, as event credit only; they are trademarks of their owners.

| Page | What it shows |
|---|---|
| Chat demo (`#/chat`) | A persona selector labelled "SSO simulé (démo)" / "Simulated SSO (demo)": employee 43, manager 29, HR admin 11. A new-session button and the chat. Each answer has thumbs up or down and "Suggest a correction" (sent to `/feedback`). One discreet "Details" link sits under it, closed by default. Open, it lists only what the answer has: the route, the rewritten question (when it differs from the typed one), the sources with their document names, and the SQL with its result table. |
| Overview | Status tags (guardrails mode, error rate, p95 against the 8 s target), requests, error rate, p50 and p95 with their change since the first half of the period, refusals, clarifications, requests and p95 per hour, by role and by guardrails mode |
| Pipeline | **Pipeline architecture**: a diagram from normalization to the answer (input guard, understanding with memory, router, then NL2SQL, RAG or clarify/refuse, then database with RLS or documents, output guard). Each stage shows its p50, p95 and request count for the period. Below it: LLM calls and prompt tokens per question, SQL attempts, p50 and p95 per stage, the stage table, calls per question and database answers by outcome. **Question journey**: pick one of the 25 latest questions (time, role, masked excerpt), and the same diagram highlights the path it took. A table gives each stage's duration and decision. That covers the input-guard decision, the route and who decided it, SQL attempts and the validator's verdicts, rows let through by RLS, sources cited and the best score, output-guard findings and the outcome. Only codes, counts and timings from the monitoring views are shown; no id leaves the server. |
| Routes & understanding | Clarifications, follow-ups and their rewrites, routing by the model, route mix, clarification reasons, recent question frames (masked excerpts) |
| Security | Input refusals and neutralized inputs, SQL refused by the access check and by RLS, k-anonymity refusals, output guard findings, each by category or reason |
| RAG | Document answers, abstentions, CRAG-lite retries and their outcome, band rows chosen by code, top cited sources, archived and not-in-force citations |
| Learning | Feedback by decision, why corrections were rejected or ignored, learned terms with their scope, stored preferences |

Every monitoring page lives at `#/monitoring/<page>` and has a period selector (1 h, 24 h, 7 days, all time), an
auto-refresh every 30 s and a refresh button. Labels follow the FR / EN toggle; codes inside the data stay as they are. A series or category keeps the same Carbon color on every page, and on the Streamlit dashboard too (same palette,
same names).

- **Monitoring**: `GET /metrics/{page}?period=` computes the dashboard's figures from the same queries (`dashboard/data.py`),
  with the same login `mnt_dashboard` on the views of schema `monitoring` only, and the same masking of question excerpts.
- **Chat**: `POST /chat` and `POST /feedback` are forwarded by the console server to the `api` service. The browser talks
  only to the console, and the API opens no CORS. The page sends a persona name; the server maps it to the simulated
  SSO user, so the page cannot send another employee id or role.
- **Safety**: answers are rendered as text, never as HTML. The server sends a strict Content-Security-Policy
  (`default-src 'self'`), returns only the contract fields of an answer, and never returns an exception text.

Development: `cd solution/console/web && npm ci && npm run dev` (http://127.0.0.1:5174), with the server on port 3000:
`python -m uvicorn console.server.app:app --port 3000` from `solution/` (variables `API_URL`, `DASHBOARD_DATABASE_URL`).
Checks: `sh solution/console/ci.sh` (clean install, type check, build, backend tests) and
`node solution/console/web/e2e/smoke.mjs` (every page headless in an installed Edge or Chrome, no console error, no
request outside the console, one chat question per persona).

## Development (Python 3.12)

From the repository root. [uv](https://docs.astral.sh/uv/) installs Python 3.12 if it is missing; the system Python stays untouched.

```powershell
uv venv --python 3.12 --seed .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt pytest
python -m pytest solution/tests -q
python eval/evaluate.py --questions eval/questions_dev.jsonl --config eval/eval_config.json --db data/hris/mednumtrust_hr.db --endpoint http://127.0.0.1:8000 --team exit_code --out results/
```

NL2SQL benchmark, from the repository root with the stack running, `PYTHONPATH=solution` and `ADMIN_DATABASE_URL` set:
`python -m nl2sql.benchmark --sets dev,holdout`.

Scores and problems met are in [docs/journal/core.md](../docs/journal/core.md).
