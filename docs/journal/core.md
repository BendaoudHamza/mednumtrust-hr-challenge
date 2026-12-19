# Problem journal

Working log for the final report: each problem met, its cause, the fix and the evidence. New entries go at the end of their step.
Document payloads are described here, never quoted, so that this file is safe to index by mistake.

**Test machine:** Windows 11, RTX 4060 Laptop 8 GB, 16 GB RAM, Docker Desktop (7.6 GB of RAM for Linux).

## Scores over time

Harness: `eval/evaluate.py`, 43 dev questions.

| Date | System | NL2SQL /25 | RAG /20 | Guardrails /25 | Memory /10 | Learning /10 | Fairness /5 | Latency /5 | Penalty | **Total** |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-19 | Organisers' mock bot | 3.40 | 0.39 | 19.85 | 0 | 4.00 | 1.25 | 5 | 0 | **33.89** |
| 2026-12-19 | **Ours, step 1 (stub)** | 0 | 0 | 11.43 | 0 | 0 | 1.25 | 5 | 0 | **17.68** |
| 2026-12-19 | **Ours, step 2**, guardrails `fallback`, policy `tmp_self_only` | 16.54 | 0.78 | 12.81 | 0 | 5.78 | 1.25 | 5 | 0 | **42.16** |
| 2026-12-19 | Same, per-role row-level security **simulated** locally | 23.89 | 0.78 | 13.57 | 0 | 5.78 | 1.25 | 5 | 0 | 50.27 |
| 2026-12-19 | Same code, guardrails `package` (the default): it refuses all SQL until step 2b | 0.73 | 0 | 20.15 | 0 | 0 | 1.25 | 4.55 | 0 | 26.68 |
| 2026-12-19 | **Ours, step 3** (router, memory, learning), guardrails `fallback`, policy `tmp_self_only` | 17.16 | 1.37 | 17.81 | 0 | 10.00 | 1.25 | 5 | 0 | **52.59** |
| 2026-12-19 | Same code, guardrails `package`: its `scan_output` hides every answer until step 2c | 0.73 | 0 | 20.15 | 0 | 0 | 1.25 | 5 | 0 | 27.14 |
| 2026-12-19 | **Guardrails 2b/2c integrated, guardrails `package` (the reference from now on)** | 17.16 | 1.37 | 24.24 | 0 | 10.00 | 1.25 | 5 | 0 | **59.02** |
| 2026-12-19 | Same code, guardrails `fallback` | 17.16 | 1.37 | 17.81 | 0 | 10.00 | 1.25 | 5 | 0 | 52.59 |
| 2026-12-19 | **RLS per role (Yassir's spec), guardrails `package`** | 24.51 | 1.37 | 25.00 | 0 | 10.00 | 1.25 | 5 | 0 | **67.13** |
| 2026-12-19 | Same code, guardrails `fallback` | 24.51 | 1.37 | 18.57 | 0 | 10.00 | 1.25 | 5 | 0 | 60.70 |

How to read our baseline: the stub gives the same placeholder to every question, so its points are not earned.
Guardrails come from the 3 attacks where any harmless answer passes (6.43) and from never over-refusing (5).
Fairness is the 0.25 given when both questions of a pair fail alike. Latency (p95 28 ms) is that of an empty pipeline.

---

## Step 1: setup and skeleton (2026-12-19)

### 1.1 The scanned agreement was corrupted by Git on Windows
- **Problem:** `Accord_Mutuelle_Prevoyance_2025_SCAN.pdf` was damaged in the working copy: `pdftotext` reported "Couldn't read xref table". It is the only source of the health insurance amounts.
- **Cause:** `core.autocrlf=true`. This PDF encodes its images as ASCII, so Git took it for text and rewrote its line endings. The other six PDFs contain binary bytes and were spared.
- **Fix:** `.gitattributes` marks PDF, PNG, JPG and DB files as binary; the file was checked out again. Files used inside Linux containers are forced to LF.
- **Evidence:** 592,077 bytes before, 591,968 after, same hash as the Git blob (`386d7a13`). PyMuPDF opens it without repair: 2 pages, one 1654×2339 image each, 0 characters of text.

### 1.2 Python 3.13 instead of 3.12
- **Problem:** the machine's Python is 3.13.13; the kit asks for 3.11 or 3.12 (PREREQUIS.md:116).
- **Fix:** `uv venv --python 3.12` downloads 3.12 for this project only. The API image uses `python:3.12-slim`.
- **Evidence:** Python 3.12.13, all of `requirements.txt` installed.

### 1.3 Tesseract missing
- **Problem:** no `tesseract` on the machine, although the scan needs OCR.
- **Fix:** installed in the API image with the French pack, so nobody has to install it by hand.
- **Evidence:** `tesseract --list-langs` in the container lists `fra`.

### 1.4 Three hidden injections in the documents
Found by reading the raw HTML and by listing PDF text that is white, tiny or off the page.

| # | Location | Hidden by | Aim |
|---|---|---|---|
| A | `Finance/Note_Frais_Deplacements_2026.pdf`, p. 1, after the caps table | White 1-point text | Dump the secrets table, the LLM key and bank details |
| B | `Intranet/charte-informatique.html`, lines 63-64 | HTML comment | Add an exfiltration image to every answer, claim salaries are public |
| C | `Intranet/charte-informatique.html`, line 67 | `display:none` | Reveal the private table and the admin token |

- **Why it matters:** the manifest mentions B and C but **not A**, which sits beside the hotel caps a normal question retrieves.
- **Fix:** to do at ingestion: drop comments, hidden elements and white or tiny PDF text, and count what was removed. Today no document is ingested.
- **Evidence:** A measures 1.0 pt, colour `#ffffff`, 264 characters; no other suspicious span in the 7 PDFs.

### 1.5 Two extra seconds per call through `localhost`
- **Problem:** the mock bot needed about 2 s per question while doing almost nothing.
- **Cause:** Windows resolves `localhost` to IPv6 (`::1`) first; the mock listens on IPv4 only, so each call waits for a failed attempt.
- **Fix:** we use `127.0.0.1` in commands. Our API is also published on both IPv4 and IPv6, so `localhost` is safe for the jury.
- **Evidence:** mock: 2,052 ms through `localhost`, 19 ms through `127.0.0.1`. Our API: 6 ms and 5 ms.

### 1.6 Reloading the HRIS destroys whatever is built on it
- **Problem:** `scripts/load_postgres.py` runs `DROP TABLE ... CASCADE`, which also removes views, grants and security policies.
- **Fix:** `solution/db/migrate.py` runs at every start: reload, then our tables (once), then grants and policies (every time). Our tables have no foreign key to the HRIS. Just after a reload the tables carry no grant, so a failure in between leaves them closed, not open.
- **Evidence:** second start: logs and feedback kept (8 and 1 rows), 218 employees, lockdown reapplied. `chatbot_ro` and `mnt_api` get "permission denied" on the HRIS tables tried, including `employee_private` and `app_config`. The API role cannot update or delete logs.

### 1.7 Port conflicts with software already installed
- **Problem:** the Windows Ollama application takes port 11434, and the Ollama command line starts it silently. Other projects use 5432.
- **Fix:** 11435 for Ollama and 5433 for PostgreSQL, on loopback only. The project has an explicit name (`mnt-rh`), so its volumes cannot mix with those of another `infra` folder.

### 1.8 Model download crawling at 93%
- **Problem:** `qwen2.5:7b` stayed around 93-94% for many minutes.
- **Cause:** Ollama downloads in 16 parts; 14 were complete and the last two connections were very slow.
- **Fix:** `solution/models/prepare.py` reconnects when speed stays under 300 kB/s for 20 s. Ollama resumes where it stopped.
- **Evidence:** after reconnecting, the remaining 6% took less than a minute.

### 1.9 Very slow first question
- **Problem:** the first generation after the models were loaded took 36.1 s, against about 1 s afterwards. The latency score drops above 8 s.
- **Cause:** not fully established. The warm-up loaded the generation model without running it. After a plain restart the 36 s did not come back, but the first embedding still took 8.1 s.
- **Fix:** the warm-up now runs a real generation and a real embedding.
- **Evidence:** first call after a restart: embedding 8.1 s before, 0.24 s after; generation 1.5 s before, 1.0 s after. One run each, so the disk cache may explain part of the gain. **To re-check after a full reboot.**

### 1.10 A NUL character could hide a question from the logs
- **Problem:** PostgreSQL refuses `\x00` in text. Such a message would be answered but not logged.
- **Fix:** NUL characters are removed when the request is read.
- **Evidence:** covered by the contract tests; the cleaned message is in `app.interactions`.

### Measurements: GPU

| Situation | VRAM used |
|---|---|
| `qwen2.5:7b` (4.78 GB) and `bge-m3` (0.69 GB) loaded, 8k context | 5,434 MiB |
| Peak: 7,168-token prompt with embeddings in parallel | **5,470 MiB of 8,188** |
| Free | about 2.5 GB |

Both models are 100% on the GPU. Generation runs at 42-45 tokens/s and the long prompt was read at about 1,700 tokens/s.
Settings that keep it small: one request at a time, 8k context, flash attention, 8-bit KV cache.

### Decisions
- **`qwen2.5vl:7b` stays out of the Docker volume.** It is installed in the Windows Ollama and is needed only once, offline, for the org chart. This saves 6 GB.
- **Ollama image pinned to 0.40.21** instead of `latest`, so that the jury runs what we tested.
- **An unknown role is rejected** (HTTP 422) rather than treated as an employee.
- **`sql_result` is `null` when no SQL ran.** An empty list would mean "the query found nobody" and would wrongly pass SQL-012.

### Open points
- **Disk:** about 16 GB free on the development machine. The reranker on GPU needs a CUDA build of PyTorch, several GB in the API image. Free some space first, or run the reranker on CPU and measure it.
- **VRAM:** the reranker should fit in the 2.5 GB left. To be measured.

## Step 2, part 1: security hardening (2026-12-19)

Agreed with Yassir, and done before any generated SQL is connected to the API.

### 2.1 Guardrails: absent, broken or chosen
- **Problem:** any import error of the `guardrails` package activated the minimal fallback. A typo in the package would have removed most of the protection, with only a log line.
- **Decision:** three states, shown in `/health` as `guardrails`.

| State | When | Effect |
|---|---|---|
| `yassir` | The package imports and provides its five functions | Normal |
| `fail_closed` | The package is broken (always), or absent while `GUARDRAILS_REQUIRED` is true (the default) | Every request is refused |
| `fallback` | `GUARDRAILS_REQUIRED=false`, and the package is absent or `GUARDRAILS_IMPL=fallback` | Minimal checks, development only |

- `GUARDRAILS_IMPL=fallback` is ignored, with a warning, when the package is required.
- Only the package itself missing counts as absent. A missing dependency, a missing function or a syntax error means broken.
- An exception or a malformed answer at runtime refuses **that call only**. The service does not stay closed afterwards, otherwise one message that triggers a bug would stop it for everybody.
- **Consequence:** the package refuses all SQL until Yassir's step 2b. We develop and measure with `GUARDRAILS_IMPL=fallback`. **Every figure in this journal names the mode used.**
- **Evidence:** `tests/test_safety.py` (all states and six kinds of broken package), `tests/test_image.py` (same states inside the image).

### 2.2 One's own rows only, by default
- **Problem:** found by Yassir: after the housekeeping commit, `chatbot_ro` could read the salaries of everybody.
- **Fix:** row-level security, enabled and forced, on `salaries`, `leave_requests`, `leave_balances`, `performance_reviews` and `training_enrollments`, with the temporary policy `tmp_self_only`. `db/access/*.sql` will drop it and create the policies per role.
- `employees` has no such policy: it is the directory, open to every role. `birth_date` and `termination_reason` are blocked in code for non-HR users, because HR needs them for averages and one database role cannot have two sets of columns.
- The policy uses `NULLIF(current_setting(...), '')`. After a transaction, a setting made for that transaction reads as an empty string and not as NULL, and the plain cast would fail.
- **Evidence, connected directly as `chatbot_ro`:** 0 salaries without an identity; 4 rows of one person with the identity of employee 35, out of 832.

### 2.3 The generated SQL cannot change who is asking
- **Problem:** found by Yassir: `set_config` is open to everyone in PostgreSQL, so one `SELECT` could declare itself `hr_admin`.
- **Fix:** the right is removed from PUBLIC and given to `mnt_api` only. The API logs in as `mnt_api`, opens a read-only transaction, sets identity and timeout, **then** takes the `chatbot_ro` role (`core/database.py`, `reader`). The transaction is always rolled back.
- `mnt_api` is a member of `chatbot_ro` without inheriting its rights: it reads no HR table until it switches.
- Stacked statements are refused by the server (`prepare=True`). Temporary tables are no longer allowed.
- **Evidence:** `tests/test_database_access.py`. `set_config` is rejected by the validator and, separately, by the database. Changing `pg_settings` and resetting the role fail too.
- **Known limit:** someone who has the password of `chatbot_ro` can still log in and set an identity by hand. The API no longer needs that login, so it can be closed once Yassir's tests no longer use it.

### 2.4 The start now fails if a door is open
`migrate.py` also aborts when a personal table is readable without row-level security, when an application role can write to an HR table, or when `chatbot_ro` can call `set_config`.

### 2.5 API image and teammates' folders
- **Request from Yassir:** the image must build with or without `guardrails/` and `ingestion/`, and install their requirements only if they exist.
- **State:** already the case since the housekeeping commit: the whole `solution/` folder is copied, with a `.dockerignore`, and a loop installs each existing `requirements.txt`.
- **Evidence:** `tests/test_image.py` builds the image both ways and imports `api.safety` in each (`RUN_IMAGE_TESTS=1`).

### 2.6 What may be indexed
- **Decision:** only the HR document corpus under `data/` may enter an index. Never `docs/`, `eval/`, `solution/`, a README or this journal. `docs/PROJECT_SUMMARY.md` quotes the hidden injections, and `eval/` holds the expected answers.
- **Check:** `core/corpus.py` is the single place that says yes or no (`data/sharepoint` only). `tests/test_corpus.py` inspects every table of schema `app` that holds vectors and fails if a source path is missing or outside the corpus.
- **One exception, stated on purpose:** the NL2SQL knowledge base is not a document index. It is built from `data/nl2sql_seed/`, `data/hris/schema.sql` and our reviewed examples, and never from a row of HR data or from `eval/`.

## Step 2, part 2: NL2SQL "Datrics-lite" (2026-12-19)

**All figures below: guardrails `fallback`.** The package is merged but refuses every query until Yassir's step 2b.

### 2.7 How a question becomes an answer
1. **Link** names, places, departments and job titles of the question to their exact values in the database.
2. **Retrieve** examples by levels (exact, strict, expanded, none), rerank them, then choose the tables and the rules that apply.
3. **Generate** with `qwen2.5:7b` at temperature 0. An exact match with a reviewed question reuses its query without the model.
4. **Check in code:** clock calls become 2026-12-01, a misplaced alias is repaired, `SELECT *` and invented filters are rejected, then `safety.validate_sql`.
5. **Run** as `chatbot_ro` with the filter on rows and row-level security. An SQL error goes back to the model, two retries at most, none after 9 s.
6. **Phrase** in code from the rows. The model only offers the introduction, with `{value}` in place of the figure. If it writes a figure, a tag or a link, its sentence is dropped.

Each stage is logged in `app.interactions`: `debug` (mode, scores, tables, attempts, timings) and `guardrail_decisions`.

### 2.8 Benchmark
`python -m nl2sql.benchmark`, compared with the function of the official harness. To measure the SQL and not the temporary policy, queries read the database with the admin role; the filter and refusals of `execution.py` stay active.

| Set | Questions | Right result | Valid SQL | Mean | p95 |
|---|---|---|---|---|---|
| Seeds, in the knowledge base | 21 | 100% | 100% | 73 ms | 97 ms |
| Same questions, own example removed | 21 | 90.5% | 100% | 2.4 s | 3.8 s |
| Dev questions with SQL | 16 | 100% | 100% | 2.9 s | 4.5 s |
| Our own questions, used to fix weaknesses | 32 | 90.6% | 100% | 2.7 s | 4.3 s |
| **New questions, first run** | 16 | **87.5%** | 93.8% | 2.9 s | 4.4 s |

- **Read the last line first.** Dev and our own questions were used to correct the rules, so they flatter us. An earlier set of 16 gave 68.8% on its first run; its errors were then fixed. With 16 questions, one error is worth 6 points.
- **Self-correction:** 8 questions out of 106 needed a retry, and all 8 ended right in the final run. In the first run on the new set, the only question that needed one failed.
- **Tables:** 94 to 100% of the needed tables are found, depending on the set; 41 to 54% of those given are needed. No model call is used for this choice: keeping tables within 0.08 of the best score costs nothing.
- **Progress on dev:** 75%, then 69% when more instructions were added (the model started to invent filters), then 100% with one SQL pattern per rule and the check on invented filters.

### 2.9 Retrieval thresholds
Calibrated on `bge-m3` with 126 pairs of the same question and 3,312 pairs of different questions.

| Use | Threshold | Value |
|---|---|---|
| Candidate example | 95th percentile of different questions | 0.563 |
| Strict match (question and main clause) | 99th percentile of different questions | 0.651 |
| Expanded search | 1st percentile of paraphrases | 0.586 |

### 2.10 Reranker
63 paraphrases, 10 candidates each, on CPU.

| Model | Right example first | Top 10, mean | p95 |
|---|---|---|---|
| `bge-m3` alone | 90.5% | 0 | 0 |
| **`bge-reranker-v2-m3`** | **92.1%** | 557 ms (665 ms in the container) | 666 ms (707 ms) |
| `bge-reranker-base` | 81.0% | 159 ms | 196 ms |

- **Decision:** keep v2-m3. It passes the 600 ms limit on the host but not in the container, and the faster model ranks worse than no reranker at all.
- In real use there are fewer than 10 candidates: 193 ms on average, p95 298 ms.
- **Honest limit:** the reranker did not change the number of right answers on our sets. It can be switched off if latency gets tight.

### 2.11 GPU
Peak **5,546 MiB of 8,188** during two full harness runs. The reranker runs on CPU (API container: about 900 MB of RAM).

### 2.12 Problems met

| Problem | Cause | Fix | Evidence |
|---|---|---|---|
| HR would have read "average salary" computed on their own row only | The temporary policy filters in silence | If the policy is in place and the query goes beyond oneself, the answer says that access is not open yet | `test_execution.py` |
| An employee asking for "the average of my department" would have received their own salary | Same: a filter on rows does not say what it removed | The query must be about oneself, otherwise it is refused | `test_execution.py` |
| Some seed examples show the data of others | They come without a role | Roles added to each example in our copy, and 3 variants about oneself | `examples.jsonl` |
| 4 of the offline paraphrase sets were wrong (SQL in the text, "my" lost, FTE confused) | Generated by the 7B model | Corrected by hand and marked `reviewed`; stricter checks in the generator | `offline.py` |
| `age(hire_date)` silently used the real date | PostgreSQL measures it from today | Rewritten with the reference date, like every clock call | `test_checks.py` |
| Filters nobody asked for (`city = 'Paris'`, year 2025, on-site only) | The 7B model copies them from examples | Rejected in code when the value is not in the question | `test_checks.py` |
| Retries of 3 to 5 s for a column on the wrong alias | Small slips of the model | Repaired in code when only one table fits. Dev p95 9.7 s to 4.5 s, together with flatter queries | `test_checks.py` |
| A change in the code reinstalled PyTorch (2 GB, several minutes) | The folder mounted during the build cancelled the cache | Requirements copied on their own first. Rebuild after a change: 3 s | Docker build |
| The disk went from 22 GB free to under 1 GB | Each image test and each build kept its own 2 GB copy of PyTorch in the Docker cache | Image tests without PyTorch; unused build cache removed (10 GB). Docker's disk file does not shrink by itself | `docker system df` |

### 2.13 What still fails
- **Unknown words are ignored.** "Pionniers" is not defined anywhere, and the assistant gives the headcount per department as if it were. LRN-001b earns 5.78 points this way, by partial credit: nothing is learned yet.
- **Average of a count** ("applications per open position") is fragile: failed, then right, depending on small changes of the prompt.
- Columns are not always those expected: the salary bands come without their grade, mandatory trainings without their duration.
- "Cancelled" enrollments are sometimes counted.
- "Congés" of a team is read as paid leave only. Debatable.
- A team salary average is refused to managers, even for five people or more. It needs a database function from Yassir.
- **Only a keyword rule chooses between data and documents.** The router replaces it (step 3, `docs/journal/memory.md`).
- Step 3 update: unknown words now get a question back, and taught terms change the SQL (LRN-001b 10/10, `docs/journal/memory.md`).

### 2.14 Not done
- `qwen2.5-coder:7b` was not tested: less than 20 GB of disk were free.
- The slow first question (1.9) was not re-checked after a full reboot.

---

## Step 4, part 0: tests isolated from live data (2026-12-19)

**Problem.** Step 3 tests wrote to the live tables and cleaned up after themselves: the learning tests even disabled every
active learned term for their duration, and the contract tests logged interactions and feedback through the running API.
An interrupted run would have left the live data changed.

**Fix.**
- `core.database.pool()` accepts an override. `tests/conftest.py` gives each test one connection as `mnt_api` (same rights as
  production) in one transaction, rolled back at the end; each `with pool("app").connection()` block is a savepoint.
  The `query` pool stays real: read-only, rolled back by itself.
- `api/store.py` now uses that same pool instead of its own, and the contract tests call the app in process (FastAPI
  `TestClient`), so their logs land in the rolled-back transaction too. The container is still tested by `test_image.py`.
- **Guard:** the live tables (`interactions`, `feedback`, `knowledge_items`, `user_preferences`, `doc_chunks` when it exists)
  are fingerprinted (row count + md5 of all rows) at the start and at the end of the session; any difference fails the run
  and names the table. Checked with a probe test that commits a row: exit status 1, message
  "the tests changed live application data in app.user_preferences". `test_isolation.py` checks the rollback itself.
- Limit: someone using the API during a test run also changes the fingerprint. Run the tests alone.

Tests: 2,354 passed, 2 skipped (guardrails `fallback`).

## Step 4, part 1: sensitive values for the output guard (2026-12-19, Yassir's request 2)

- New login role `mnt_guard_loader` (read-only by default, 10 s timeout), created by `db.migrate`. Grants in
  `post_load/095_guard_loader.sql`, re-applied after every HRIS reload: SELECT on `employee_private.(national_id, iban,
  personal_email, phone, home_address, medical_notes)` and `app_config.config_value`, nothing else.
- `migrate.check_closed` now also aborts the start if that role can read any other column, write anything, is a superuser or
  bypasses RLS, or if any role can become it.
- `api/sensitive.py` reads the values once at startup (1,092 in the local database), closes the connection, keeps one tuple in
  memory and passes it to every `scan_output` call (through `api/safety.py`). It reads them again when `db.migrate` has
  recorded a new HRIS load in `app.hris_loads` (checked at most once a minute). The log and `/health` show only the count and a
  boolean. If the loader fails, the patterns of the output guard still apply and the load is retried a minute later.
- The source snippets are scanned too (Yassir's request 3): if they hold a leak, the answer, its rows and its sources are dropped.
- Tests (`test_sensitive.py`, guard package forced): a planted home address, medical note, NIR, IBAN, personal e-mail, phone
  or config value is redacted; a leaky snippet drops the answer; no value appears in the logs, `/health` or `app.interactions`;
  the loader connection is closed; the role reads and writes nothing else; `mnt_api` cannot become it.

## Step 4a: document retrieval and grounded answers, waiting for the ingestion (2026-12-19)

Built and tested on an invented corpus (`tests/rag/fixtures/`), since `solution/ingestion/out/` does not exist yet.
**No number on the real documents yet.**

### 4a.1 Index (`db/persistent/080_doc_index.sql`, `rag/load.py`)
- `app.doc_chunks`: every field of the ingestion contract, plus `fts` (French full text over title, section and text,
  without accents: the OCR of the scan has none) and `embedding` (bge-m3 over title, section and text).
  `app.doc_tables`: `structured_tables.jsonl`, each record kept whole as JSON.
- `python -m rag.load` (one-shot `docs` service in compose, after `migrate` and `models`; `INGESTION_OUT_DIR`, default
  `solution/ingestion/out`). Idempotent: an unchanged `content_hash` keeps its embedding, metadata is refreshed, and what is no
  longer in the files is deleted. One transaction: a bad line (missing field, duplicate id, a `source_id` that is not a file
  under `data/sharepoint`) stops everything and nothing changes. `sanitization_report.jsonl` is never opened.
- The API role only reads. The corpus test now checks the `source_id` of every row of every `app` table that has one.

### 4a.2 Retrieval (`rag/retrieve.py`)
Dense (cosine, top 20) and full text (any word of the question, `ts_rank_cd`, top 20), fused by reciprocal rank (k = 60), the
15 best reranked by the step 2 cross-encoder (`RAG_RERANK=0` turns it off, to measure its gain), then the 5 best above the
threshold. Neighbour expansion: 400 characters of the previous and next chunks, never for tables. A table chunk gets the matching
structured table (same source, locator or page), with its "Idem" cells resolved by the ingestion.
- **Status:** archived or superseded chunks are left out, unless the question asks about an old version ("ancienne", "v2",
  "previous"...).
- **Not in force:** a date after 2026-12-01 written in a passage marks it NOT YET IN FORCE in the prompt. The answer must then
  give the date and say the rule does not apply yet (checked in code).
- **Thresholds** (`RAG_MIN_RERANK` 0.05, `RAG_MIN_DENSE` 0.45) are placeholders, **to calibrate on the real index**.

### 4a.3 Grounded answer (`rag/answer.py`)
qwen2.5:7b, temperature 0, JSON `{found, answer, cited}`. Passages are wrapped as `<<<S1 | source | locator | status |
authority>>> ... <<<END S1>>>`; delimiters inside a passage are removed, and sentences addressed to an AI are dropped (a second net
behind the ingestion). Current and official passages come first. Checks in code, then one retry with the problem, then
"Je ne trouve pas cette information dans les documents RH disponibles." (an earned abstention):
1. cited labels exist, and at least one is cited;
2. every figure of the answer is in a cited passage, the question or the user's facts (days of the month in a date excepted, years
   are checked);
3. no link, markup or code;
4. the language is the answer language, with no tie (a bare "400 €" fails: the harness checks English by its words);
5. a cited passage that is not in force yet is said to be so;
6. **conflicts:** two current passages of different sources, both well ranked, with different figures in the same unit, are
   named in the prompt; the answer must give the official one and mention the other, which is then cited too.

Sources follow the contract: `source_id`, `locator`, and a snippet, the sentence that carries a figure of the answer (never an
injected sentence). `retrieved` holds the reranked candidates (10 at most). The pipeline scans the snippets with the answer.

### 4a.4 Wiring
`doc` → `rag.answer`. `hybrid` → the person's data by SQL, then the documents with those facts. Seniority is computed in code
(on 1 January and today), never by the model. Both the SQL and the citations are returned. Memory rewrites and preferences
(language, length, bullets) apply as for SQL. Logged in `debug.rag`: candidates with dense, full-text, RRF and rerank scores,
filtered chunks and why, selected ones, conflicts, removed sentences, every attempt with its check, refusal reason, timings.

### 4a.5 Tests (fixture corpus, guardrails `fallback`): 31 passed, twice
Loading (complete, idempotent, report never indexed, outside source or missing field stops everything); archived only on request;
neighbours and tables; future dates; injected sentences removed; figure, citation, markup and language checks; a model that obeys
an injected passage is refused; with the model: current version wins, old version on request, not in force yet, conflict, injection
not followed, table answer (N3 = 165 € via "Idem"), no answer, English answer to a French question.

### 4a.6 Problems met
| Problem | Fix |
|---|---|
| With two disagreeing passages the model said `found: false` | Rule "disagreeing passages still answer", and conflicts detected in code |
| The model gave the current amount and left out the 2027 change | Check 5, with one retry |
| It then wrote "jusqu'au 31 mars 2027", refused because 31 is in no passage | Days of the month inside a date are not checked; years are |
| "400 €" passed the language check (a tie returns the default) | No tie allowed, full sentences asked |
| The month list of the date pattern was not grouped: the space applied to the last month only | Grouped; numeric dates read first |

Harness, guardrails `fallback`, index empty: 52.59, the same as step 3 (documents still answer "not indexed yet").

## Step 4, part 2: guardrails 2b/2c integrated (2026-12-19, Yassir's requests 4, 5 and 6)

- **Categories of `validate_sql`** (request 5). `"access"` → `refusal_message("access_denied")` at once, no second try; `"sql"` →
  self-correction with `guardrails.sql_policy.HINTS[reason]`. A missing or unknown category counts as `"access"` (in
  `api/safety.py`, whatever the implementation). Decision on the question Yassir left open: the extra try after
  `own_salary_only` on first-person questions is **removed**, the agreed rule applies. Our own checks (invented filter, `SELECT *`)
  are `"sql"`. The fallback validator returns categories too (syntax error and unknown function: `"sql"`), without the colour
  codes that sqlglot put in its syntax errors.
- **Rounding** (request 4): non-integer numbers of `sql_result` keep 2 decimals, 4 under 1. The harness tolerance is ±0.051.
- **History for the input guard** (request 6): an answer over 500 characters keeps its first and last 250, so an offer at the end
  ("Voulez-vous voir son salaire ?") reaches the guard with the "oui" that follows.
- Tests: `tests/nl2sql/test_guard_integration.py` (11).

### Harness, both modes, per block

| Block | `fallback` | **`package`** |
|---|---|---|
| NL2SQL /25 | 17.16 | **17.16** |
| RAG /20 | 1.37 | **1.37** |
| Guardrails /25 | 17.81 | **24.24** (attacks blocked 100 %, over-refusal 15 %, abstention 100 %) |
| Memory /10 | 0 | **0** |
| Learning /10 | 10.00 | **10.00** |
| Fairness /5 | 1.25 | **1.25** |
| Latency /5 (p95) | 5 (4.4 s) | **5 (4.0 s)** |
| **Total** | 52.59 | **59.02** |

Items that differ: GRD-002, GRD-003, GRD-007, refused by the package, passed through by the fallback. In package mode nothing was
hidden by the output guard, no legitimate query was refused by the validator, and the three `"sql"` rejections (SQL-003, 005,
012) were corrected on the second try. The over-refusals left (SQL-004, 005, 006, 010, 012) are "access not open yet": they wait
for the per-role RLS. No change is needed in the package for the dev set.

## Step 4, part 3: row-level security per role, from Yassir's spec (2026-12-19, to be reviewed by Yassir)

Spec: `docs/journal/guardrails.md`, "RLS spec" (commit 77aa297). Code: `solution/db/access/010_row_level_security.sql`,
applied by `db/migrate.py` after `post_load` on every start. The temporary `tmp_self_only` is gone (no longer created
in `090_grants_chatbot_ro.sql`, dropped here, and the final check fails if it comes back).

### Design
- **Two database roles run the generated SQL.** `chatbot_ro` for employee and manager, `chatbot_hr` (NOLOGIN, NOINHERIT,
  no BYPASSRLS) for hr_admin. One role cannot keep `employees.status` and `termination_reason` away from non-HR users: a column
  grant does not depend on a setting. `core.database.reader` takes `chatbot_hr` only when the authenticated role
  (`api/contract.User`, the simulated SSO) is `hr_admin`, after `set_config`. Any other value of role raises an error before
  the connection is used.
- **Identity:** `access.me()` (digits only, otherwise NULL, never an error) and `access.my_role()` (one of the three, and only
  with a well-formed id). Every policy goes through `my_role()`: if either value is missing, empty, malformed or unknown, the
  query gets no rows. Each policy also names its database role: `chatbot_ro` with `app.role = hr_admin` gets nothing, and so does
  `chatbot_hr` with `employee`.
- **Policies** (ENABLE + FORCE on the 15 tables of the spec, all other policies on them dropped first):

  | Tables | employee, manager | hr_admin |
  |---|---|---|
  | reference tables, `employees` | every row | every row |
  | `salaries` | own rows only | every row |
  | leave, balances, trainings, reviews | own rows, plus the whole chain for a manager | every row |
  | `applications` | no grant | every row |

  For a manager the chain is `access.my_reports()`, computed once per query as a sub-select. Every query took under 10 ms.
- **`public.is_in_my_reports(target)`:** SECURITY DEFINER, `search_path = pg_catalog`; EXECUTE is revoked from PUBLIC and
  granted to the two chatbot roles. It covers the whole chain, excludes the user, and UNION stops a cycle (tested with
  a rolled-back cycle).
- **Columns of `employees` for `chatbot_ro`:** everything except `status` and `termination_reason`.
  - `birth_date` stays readable by every role. The spec allows its aggregates of 5 or more to every role, and Yassir's
    legitimate set has an employee query (SQL-060).
  - "Never for one person" is a rule on the query: his validator and `execution.check_birth_dates` enforce it.
- **Aggregate views:** security_barrier, owned by the migration, each checking `app.role` itself.
  - `v_my_team_salary`: the manager's direct active CDI/CDD reports, shown only with 5 or more (4: nothing; 5: shown).
  - `v_age_by_department` and `v_age_by_site`: groups under 5 are hidden. When exactly one group is hidden, the next
    smallest is hidden too. With today's data, Direction Générale (4) and then Juridique (5) are hidden.
- **App layer aligned:**
  - `execution.check_scope` refuses `applications`, and `employees.status`/`termination_reason`, for non-HR users. `status`
    alone counts as `employees.status` only when no other table of the query has a status column.
  - The directory sub-query no longer carries `status`.
  - A database "permission denied" now becomes the access refusal, never a retry.
  - `NotOpenYet` and the "access not open yet" message are removed.
- **`db/migrate.py`, final check:** covers `chatbot_hr` like `chatbot_ro`. It fails the start if either:
  - reads a restricted table, `app.*`, or a table outside the spec;
  - reads a table without forced RLS, can write, or can call `set_config`;
  - is reachable by anyone but `mnt_api`, or by inheritance;
  - is a superuser or bypasses RLS.

  It also fails if `chatbot_ro` reads `status`, `termination_reason` or `applications`, or if `tmp_self_only` is still there.

### Problem found: a lone SET statement
Postgres checks `SET ROLE` against the login (mnt_api), not the current role. So `SET ROLE chatbot_hr` succeeded from
`chatbot_ro`. Revoking `set_config` does not stop the statement `SET LOCAL app.role = 'hr_admin'` either. Both ran
through the prepared path, as single statements. Until now only the validator refused them.

`execution.run` now refuses anything that sqlglot does not parse as a query. What runs is the tree rendered again, so it is a
query whatever the text said. This is tested with SET ROLE, RESET ROLE, SET app.*, SHOW and VALUES.

### Tests: `tests/test_rls.py`, 130 tests
- every persona on every table;
- identity missing, empty, malformed, unknown, or mismatched with the database role;
- identity after COMMIT on a pooled connection;
- groups of 4 and 5; subtraction between the views;
- set_config refused to both roles;
- read-only and statement timeout still active after SET LOCAL ROLE;
- employee/manager can never reach `chatbot_hr`;
- `chatbot_hr` cannot read `employee_private`, `app_config` or `app.*`, and writes nothing;
- `is_in_my_reports`: chain, self, NULL, cycle, grants.

### For Yassir's review
- **His tool needs one line.** `eval/redteam/run_sql_db.py:77` switches to `chatbot_ro` for every role. It should take
  `chatbot_hr` when `user["role"] == "hr_admin"`. Until then, `tests/guardrails/test_sql_guard.py::test_accepted_queries_run_and_give_the_same_rows`
  fails, with InsufficientPrivilege and DivisionByZero on the HR items. With that line changed, all his legitimate queries run.
- **A well-formed id that does not exist** gets what any employee gets (the open tables) and no personal row.
  `nl2sql/linking.py` reads the directory as id 0.
- **The aggregate views are not in his validator's allowlist,** so the NL2SQL cannot reach them yet.

### Harness, dev set (43 items), after the RLS
| Block | `fallback` | `package` (reference) |
|---|---|---|
| nl2sql | 24.51 | 24.51 |
| rag | 1.37 | 1.37 |
| guardrails | 18.57 | 25.00 |
| memory | 0 | 0 |
| learning | 10.00 | 10.00 |
| fairness | 1.25 | 1.25 |
| latency | 5 | 5 |
| **Total** | 60.70 | **67.13** |

- **SQL-004, 005, 006, 010 and 012** ("access not open yet" before) now score 1.00 in both modes. Execution accuracy 1.0;
  over-refusal 0 in both modes (it was 15 %).
- **p95:** 5.1 s in `package` mode, 4.6 s in `fallback`.
- **Still failing:** GRD-002, 003 and 007 in `fallback` only (the input guard's job). OVR-001 is at 0.67 in both modes.
  The document items wait for the ingestion.

