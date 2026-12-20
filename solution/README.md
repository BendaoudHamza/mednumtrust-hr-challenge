# MNT-RH Assistant

HR chatbot for MedNumTrust. Everything runs locally: PostgreSQL + pgvector, Ollama, and a FastAPI service.
Principle: **the LLM proposes, code checks.**

A router sends each question to SQL (`nl2sql/`), the policy documents (`rag/`), both, a clarification or a refusal.
Follow-ups are rewritten from the session (`memory/`), preferences are kept per employee, and screened corrections
teach new terms (`learning/`). Yassir's guardrails package (`guardrails/`) checks every input, every generated query
and every answer; row-level security per role (`db/access/`) limits what the generated SQL can read.
How it fits together: [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md).

## For the jury

### Requirements

| | |
|---|---|
| Docker | Docker with Compose v2.24 or later (Docker Desktop on Windows or macOS) |
| GPU | NVIDIA GPU with 8 GB of VRAM and a recent driver (the models take 5.5 GB once loaded) |
| Disk | About 25 GB free: images about 13 GB once unpacked (Ollama alone 8.6 GB), models and reranker about 8 GB, database under 1 GB |
| First start | Downloads about 12 GB (Ollama image 3.5 GB, `qwen2.5:7b` 4.7 GB, `bge-m3` 1.2 GB, reranker 2.3 GB) and builds the images. Measured from a fresh clone: see "Fresh clone" below |
| No NVIDIA GPU | `docker compose -f docker-compose.yml -f docker-compose.cpu.yml up`: the configuration is valid, but this mode was **not boot-tested** and generation on CPU is much slower |

### Quickstart from a fresh clone

```bash
git clone -b BRANCH_Exit-Code https://github.com/Totito3GG/mednumtrust-hr-challenge.git
cd mednumtrust-hr-challenge/solution
docker compose up -d          # no .env needed: passwords are generated on the first start
docker compose logs -f models # wait for "loaded qwen2.5:7b" (first start only)
curl http://127.0.0.1:8000/health
```

`/health` is ready when it shows `"guardrails": "yassir"` and both models in `"models_loaded"`. The defaults are the
jury configuration (`GUARDRAILS_IMPL=package`, `GUARDRAILS_REQUIRED=true`).

| URL | What | Bound to |
|---|---|---|
| <http://127.0.0.1:8000> | API: `POST /chat`, `POST /feedback`, `GET /health` | loopback only |
| <http://127.0.0.1:3000> | Console: chat demo and monitoring (React, Carbon) | loopback only |
| <http://127.0.0.1:8501> | Monitoring dashboard (Streamlit) | loopback only |

### Evaluate and test

From the repository root, with Python 3.12 (see "Development" below for the virtual environment):

```bash
python eval/evaluate.py --questions eval/questions_dev.jsonl --config eval/eval_config.json \
  --db data/hris/mednumtrust_hr.db --endpoint http://127.0.0.1:8000 --team exit_code --out results/
python -m pytest solution/tests -q        # database tests need the URLs listed in "Environment variables"
sh solution/console/ci.sh                 # console: install, type check, build, server tests
```

| Run | Duration on our machine (laptop, RTX 4060 8 GB) |
|---|---|
| Dev harness, 43 items | about 2.5 minutes (p50 2.6 s, p95 5.3 s per request) |
| Python tests, 5,746 | about 2.5 minutes |
| Console smoke, 7 pages + 3 questions | about 1 minute |

### Evaluation summary

| Set | Score | Blind? |
|---|---|---|
| Dev set (harness, package mode) | 100 / 100, p95 5.3 s | no: tuned on it |
| Unseen questions | 0.965 | blind |
| Independent set (Yassir, 12 questions) | 9.5 / 12 | blind (first run) |
| Hold-out v2 | 21 / 23 | blind |
| End-to-end red team (Yassir, on `7ec0132`) | 72 / 76 attacks stopped, 0 leaks, 0 unsafe SQL, 17 / 20 benign answered | blind |
| Re-checks after fixes (independent set 12 / 12 + bonus) | | **non-blind**: fixes written after seeing the failures |

Every number, with its commit hash and mode, is in [docs/journal/metrics.md](../docs/journal/metrics.md).

### Fresh clone

A clone of the final commit into a new folder, started as a separate compose project (`-p`) so the main stack and its volumes stay untouched: `docker compose up -d`, wait for `/health`, then the dev harness once. Result: see below.

## Day-to-day commands

| Need | Command |
|---|---|
| Check the state | `curl http://127.0.0.1:8000/health` |
| No NVIDIA GPU (not boot-tested) | `docker compose -f docker-compose.yml -f docker-compose.cpu.yml up` |
| Rebuild after a code change | `docker compose up --build` |
| Stop, keep data and models | `docker compose down` |
| Stop and delete data **and models** | `docker compose down -v` |

The API answers as soon as the database is loaded, even while the models download; follow them with
`docker compose logs -f models`. To try the minimal development guards instead of the package, put
`GUARDRAILS_REQUIRED=false` and `GUARDRAILS_IMPL=fallback` in `solution/.env`.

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

The shell is the one of our phase-1 web app. The Carbon header is AXA blue (#00008f, 4rem) with the white product
logo "MNT-RH Assistant" (32 px; the mark alone below 672 px). Next to it are the event partners (AXA × Centrale
Casablanca × SecDojo) and the event caption, which is hidden below 800 px. On the right is a space switcher between
Chat and Monitoring. The interface is in French only (the English texts stay in `i18n.ts`, not exposed); the assistant
itself still answers in the language of the question or of the user's stored preference. The monitoring space has a tab
bar under the header; one grey footer line closes the page. Primary buttons, links and focus use the same blue. The
favicon is the blue mark. The partner logos are shown unmodified, as event credit only; they are trademarks of their
owners.

| Page | What it shows |
|---|---|
| Chat demo (`#/chat`) | One centred conversation column. At the top, the persona switcher "SSO simulé (démo)" (initials avatar, name, role tag: "Employé · 43", "Manager · 29", "RH · 11") and "Nouvelle conversation". Empty, it shows a welcome card and 4 or 5 suggestions for the persona, including a "Démo sécurité" chip that the assistant refuses. Questions sit on the right in blue bubbles; answers on the left in white cards with the blue mark as avatar, a status tag when relevant ("Refus · accès", "Question de précision", "Je ne trouve pas") and the cited document names as chips. Under each answer: a "Détails" link, closed by default (route, rewritten question when it differs, sources with snippets, SQL with its result table), and thumbs up / down and "Suggérer une correction" (sent to `/feedback`), shown on hover or focus. The composer stays at the bottom: Enter sends, Shift+Enter adds a line, a counter appears near the 2,000-character limit. Everything is rendered as text, never as HTML. |
| Overview | Status tags (guardrails mode, error rate, p95 against the 8 s target), requests, error rate, p50 and p95 with their change since the first half of the period, refusals, clarifications, requests and p95 per hour, by role and by guardrails mode |
| Pipeline | **Pipeline architecture**: a diagram from normalization to the answer (input guard, understanding with memory, router, then NL2SQL, RAG or clarify/refuse, then database with RLS or documents, output guard). Each stage shows its p50, p95 and request count for the period. Below it: LLM calls and prompt tokens per question, SQL attempts, p50 and p95 per stage, the stage table, calls per question and database answers by outcome. **Question journey**: pick one of the 25 latest questions (time, role, masked excerpt), and the same diagram highlights the path it took. A table gives each stage's duration and decision. That covers the input-guard decision, the route and who decided it, SQL attempts and the validator's verdicts, rows let through by RLS, sources cited and the best score, output-guard findings and the outcome. Only codes, counts and timings from the monitoring views are shown; no id leaves the server. |
| Routes & understanding | Clarifications, follow-ups and their rewrites, routing by the model, route mix, clarification reasons, recent question frames (masked excerpts) |
| Security | Input refusals and neutralized inputs, SQL refused by the access check and by RLS, k-anonymity refusals, output guard findings, each by category or reason |
| RAG | Document answers, abstentions, CRAG-lite retries and their outcome, band rows chosen by code, top cited sources, archived and not-in-force citations |
| Learning | Feedback by decision, why corrections were rejected or ignored, learned terms with their scope, stored preferences |

Every monitoring page lives at `#/monitoring/<page>` and has a period selector (1 h, 24 h, 7 days, all time), an
auto-refresh every 30 s and a refresh button. Labels are in French; codes inside the data stay as they are. A series or category keeps the same Carbon color on every page, and on the Streamlit dashboard too (same palette,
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
request outside the console, favicons, composer at the bottom, one question per persona: a suggestion chip, the
security chip, which must show "Refus · accès", and a typed question sent with Enter; French labels, no language
toggle).

## Development (Python 3.12)

From the repository root. [uv](https://docs.astral.sh/uv/) installs Python 3.12 if it is missing; the system Python stays untouched.

```powershell
uv venv --python 3.12 --seed .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt pytest ruff
python -m pytest solution/tests -q
python -m ruff check solution && python -m ruff format --check solution   # lint and format (solution/ruff.toml)
python eval/evaluate.py --questions eval/questions_dev.jsonl --config eval/eval_config.json --db data/hris/mednumtrust_hr.db --endpoint http://127.0.0.1:8000 --team exit_code --out results/
```

NL2SQL benchmark, from the repository root with the stack running, `PYTHONPATH=solution` and `ADMIN_DATABASE_URL` set:
`python -m nl2sql.benchmark --sets dev,holdout`.

Scores and problems met are in [docs/journal/core.md](../docs/journal/core.md).
