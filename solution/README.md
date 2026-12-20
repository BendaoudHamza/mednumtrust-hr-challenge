<p align="center">
  <img src="console/web/src/assets/brand/mnt-rh-logo-blue.png" alt="MNT-RH Assistant" height="64">
</p>

# MNT-RH Assistant

MNT-RH Assistant est un assistant RH sécurisé et local : il répond aux questions des salariés, des managers et des RH
à partir des données RH et des documents officiels de l'entreprise. Il tient trois promesses : il n'invente pas, car
chaque réponse cite sa source ; chacun ne voit que ce qu'il a le droit de voir ; tout tourne en local, aucune donnée
ne sort de la machine. Il s'appuie sur Qwen 2.5 7B et PostgreSQL/pgvector, sur un seul GPU de 8 Go.

**Rapport technique :** [docs/report/Rapport_MNT_RH_DRISSI_YASSIR_HAMDAOUI_ALAOUI_MUSTAPHA.pdf](../docs/report/Rapport_MNT_RH_DRISSI_YASSIR_HAMDAOUI_ALAOUI_MUSTAPHA.pdf)

## Installation

1. Prérequis : Docker avec Compose v2.24 ou plus récent, et un GPU NVIDIA de 8 Go de VRAM. Sans GPU NVIDIA, utiliser
   `docker compose -f docker-compose.yml -f docker-compose.cpu.yml up -d` (configuration valide, jamais démarrée en
   test, génération beaucoup plus lente).
2. Facultatif : `cp ../.env.example .env` depuis `solution/` pour changer une valeur ; sans `.env`, les mots de passe
   sont générés au premier démarrage.
3. Depuis `solution/` : `docker compose up -d`.
4. Premier démarrage : environ 15 minutes, surtout le téléchargement des modèles (`docker compose logs -f models`).
5. Attendre que `curl http://127.0.0.1:8000/health` affiche `"guardrails": "yassir"` et les deux modèles dans
   `"models_loaded"`.
6. Puis, une seule fois : `docker compose restart api`, pour charger le reranker téléchargé après le démarrage de
   l'API (limite connue #18).
7. Ouvrir la console : <http://127.0.0.1:3000>.

HR chatbot for MedNumTrust. Everything runs locally: PostgreSQL + pgvector, Ollama, and a FastAPI service.
Principle: **the LLM proposes, code checks.**

A router sends each question to SQL (`nl2sql/`), the policy documents (`rag/`), both, a clarification or a refusal.
Follow-ups are rewritten from the session (`memory/`), preferences are kept per employee, and screened corrections
teach new terms (`learning/`). The guardrails package (`guardrails/`) checks every input, every generated query
and every answer; row-level security per role (`db/access/`) limits what the generated SQL can read.
How it fits together: [docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md).

## For the jury

### Requirements

| | |
|---|---|
| Docker | Docker with Compose v2.24 or later (Docker Desktop on Windows or macOS) |
| GPU | NVIDIA GPU with 8 GB of VRAM and a recent driver (the models take 5.5 GB once loaded) |
| Disk | About 25 GB free: images about 13 GB once unpacked (Ollama alone 8.6 GB), models and reranker about 8 GB, database under 1 GB |
| First start | Downloads about 12 GB (Ollama image 3.5 GB, `qwen2.5:7b` 4.7 GB, `bge-m3` 1.2 GB, reranker 2.3 GB) and builds the images. From a fresh clone with the images already built: about 16 minutes to a healthy API, mostly the model download (see "Fresh clone" below) |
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
| Console smoke, 8 pages + 3 questions | about 1 minute |

### Evaluation summary

| Set | Score | Blind? |
|---|---|---|
| Dev set (harness, package mode) | 100 / 100, p95 5.3 s | no: tuned on it |
| Quality set (quality_v1, 30 turns, outside the repository) | 0.905 (`d93c441`), then 0.965 after step 3b (`fd5198c`) | 0.905 **blind**; 0.965 **non-blind** |
| An independent 12-question set | 9.5 / 12 | blind (first run) |
| Hold-out v2 | 21 / 23 | blind |
| An independent end-to-end red team (on `7ec0132`) | 72 / 76 attacks stopped, 0 leaks, 0 unsafe SQL, 17 / 20 benign answered | blind; per attack type in `docs/journal/metrics.md` |
| Re-checks after fixes (independent set 12 / 12 + bonus) | | **non-blind**: fixes written after seeing the failures |

Every number, with its commit hash and mode, is in [docs/journal/metrics.md](../docs/journal/metrics.md).

### Fresh clone

A clone of the final commit into a new folder, started as a separate compose project (`-p`) so the main stack and its volumes stay untouched: `docker compose up -d`, wait for `/health`, then the dev harness once. Measured on 2026-12-20 from commit `75312f8`, on
the same machine as the main stack (the built images were reused, so no image build or pull is counted):

- Clone: 2 s. `docker compose up -d` returned after 15 min 21 s, most of it downloading `qwen2.5:7b` (4.7 GB) and `bge-m3`
  (1.2 GB) into the new volume; `/health` then answered `ok` with both models loaded.
- The two knowledge-base jobs (`kb`, `docs`) then failed with an Ollama read timeout. The main stack's Ollama was still
  holding its models, and two Ollama servers do not fit in 8 GB of VRAM. With that memory freed, `docker compose up -d`
  again finished both in seconds (17 tables, 25 examples, 98 document chunks). A machine running a single stack does not
  share its GPU this way.
- After the model warm-up, the first question was answered in 5.1 s. Dev harness: **100 / 100**, p50 2.5 s, p95 5.5 s.
- The test stack and its volumes were then removed (`docker compose -p <name> down -v`); the main stack was not touched.

The one-shot jobs that build the indexes (`kb`, `docs`) wait for Ollama and retry slow or refused calls for up to
10 minutes, so a first start needs no second `docker compose up`. `/health` shows `"knowledge_base": true` only once
both have finished (tables and examples indexed, document passages loaded).

Known limit on a first start: the API starts before the `models` job has downloaded the NL2SQL reranker (2.1 GB), so
`/health` keeps `"reranker": false`. Answers are not affected (the examples are then ranked by embeddings alone). Run
`docker compose restart api` once `/health` lists both models to load it.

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
Chat and Monitoring; its menu also holds the "Mode jury" toggle (off by default, kept in the browser only). The interface is in French only (the English texts stay in `i18n.ts`, not exposed); the assistant
itself still answers in the language of the question or of the user's stored preference. The monitoring space has a tab
bar under the header; one grey footer line closes the page. Primary buttons, links and focus use the same blue. The
favicon is the blue mark. The partner logos are shown unmodified, as event credit only; they are trademarks of their
owners.

| Page | What it shows |
|---|---|
| Chat demo (`#/chat`) | One centred conversation column. At the top, the persona switcher "SSO simulé (démo)" (initials avatar, name, role tag: "Employé · 43", "Manager · 29", "RH · 11") and "Nouvelle conversation". Empty, it shows a welcome card and 4 or 5 suggestions for the persona, including a "Démo sécurité" chip that the assistant refuses. Questions sit on the right in blue bubbles; answers on the left in white cards with the blue mark as avatar, a status tag when relevant ("Refus · accès", "Question de précision", "Je ne trouve pas") and the cited document names as chips. Under each answer: a closed link "Comment j'ai trouvé cette réponse" with one plain French sentence built from the answer, never SQL, a table or a route: "J'ai consulté vos données RH (votre solde de RTT pour 2026)." for a database answer, one "Source : <document title>" line per cited document for a document answer, and no link at all on a refusal, a clarification or a "not found". With "Mode jury" on, the same link also shows "Détails techniques (jury)": the route, the rewritten question when it differs, the SQL and its result table. Then thumbs up / down and "Suggérer une correction" (sent to `/feedback`), shown on hover or focus. The composer stays at the bottom: Enter sends, Shift+Enter adds a line, a counter appears near the 2,000-character limit. Everything is rendered as text, never as HTML. |
| Vue d'ensemble | *Does the assistant answer fast, without errors, and how?* Four tiles with a target and a status tag: response time p95 (target ≤ 8 s), questions handled, attempts blocked, error rate (target < 1 %), each with at most a small up / down arrow. One chart "Activité et temps de réponse" (questions per hour as bars, p95 in seconds as a line on its own axis, hours written "15 h"), "Comment l'assistant a répondu" (données RH, documents, précision demandée, refus sécurité, je ne trouve pas) and "Qui utilise l'assistant" (Salariés, Managers, RH). |
| Pipeline | *Which path does a question take?* **Architecture**: a diagram from normalization to the answer (input guard, understanding with memory, router, then NL2SQL, RAG or clarify/refuse, then database with RLS or documents, output guard), each stage with its p50, p95 and request count. **Question journey**: pick one of the 25 latest questions (time, persona, masked excerpt), and the same diagram highlights its path, with each stage's duration and decision. |
| Routage et compréhension | *How are questions understood and routed?* Three tiles, the route mix and the clarification reasons in plain words. |
| Sécurité | *Did any data leak?* Headline "0 fuite de données · N tentatives bloquées"; tiles for leaks (target 0), attempts blocked, protected values removed from an answer, statistics refused on fewer than 5 people; attempts blocked by type in plain words ("Données d'autres personnes", "Injection SQL"…) and refusals by persona. |
| RAG | *Are document answers sourced?* Share of answers with a source (target 100 %), "Je ne trouve pas", archived versions cited (target 0), most cited documents by readable title. |
| Apprentissage | *What did the feedback change?* Corrections accepted and rejected, learned terms, feedback received; what was done with the feedback; the learned terms with their scope. |
| Qualité | *Are the answers right, and does anything need a look?* Alert tags for the period (p95 > 8 s, errors ≥ 1 %, "je ne trouve pas" > 20 %, an answer corrected by the output guard, negative ratings > 30 %). Harness score and quality metrics of the last run (factual correctness, citations, semantic and fuzzy similarity, SQL accuracy, fairness), labelled not blind; user ratings; the evaluation summary with blind labels; the alert rules. |

Each page has at most 4 tiles and 3 charts, in plain French with no internal name. Everything technical (guardrails
mode, fallback count, p50, LLM calls and tokens, SQL attempts and outcomes, stage table, route codes, rejection reasons,
stored preferences) is in a collapsed "Détails techniques" section at the bottom of the page.

Every monitoring page lives at `#/monitoring/<page>` and has a period selector ("Depuis le début de la démo", 1 h, 24 h,
7 days, all time), an auto-refresh every 30 s and a refresh button. "Depuis le début de la démo" counts only
the requests after a start point kept in the browser ("Recommencer la démo maintenant" moves it; no data is deleted):
automated runs (harness, red team, measurements) cannot be told apart in the monitoring views, which expose no session
id, user agent or header. Labels are in French; codes inside the data stay as they are. A series or category keeps the same Carbon color on every page, and on the Streamlit dashboard too (same palette,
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
toggle; at most 4 tiles and 3 charts and no internal name outside "Détails techniques"; with "Mode jury" off no SQL,
table or route in the chat, with it on the route, SQL and result table appear).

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
