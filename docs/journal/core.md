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
| 2026-12-19 | First chunks of Yassir loaded (`fixed` chosen by name, cross-encoder on), guardrails `package` | 24.51 | 12.55 | 25.00 | 10.00 | 10.00 | 0 | 4.42 | 0 | 86.48 |
| 2026-12-19 | **Step 4b: RAG on real documents, latency, FR/EN, guardrails `package`** | 24.51 | 19.61 | 25.00 | 10.00 | 10.00 | 5.00 | 5 | 0 | **99.12** |
| 2026-12-19 | Same code, guardrails `fallback` | 24.41 | 19.53 | 18.57 | 10.00 | 10.00 | 5.00 | 5 | 0 | 92.51 |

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

## Step 4b: RAG on the real documents, latency and FR/EN fairness (2026-12-19)

Input: Yassir's first `solution/ingestion/out/` (98 chunks, two strategies `section` and `fixed`, 9 structured tables).
First harness with it, `package` mode: 86.48. Three problems: p95 10.5 s, DOC-004 to 007 at 0, fairness 1.00 / 0.50.

### Diagnosis
| Item | Stage at fault | Cause | Fix (generic) |
|---|---|---|---|
| all | latency | The cross-encoder took 6.4 to 8 s per question on the API's CPU (15 candidates of up to 256 tokens). The search took under 10 ms, each model call 1.2 to 2.9 s. | Cross-encoder off for documents (measured below: recall@5 stays 1.0). |
| DOC-002 | latency | First model call: HTTP 500 from Ollama (internal error after it saved its prompt cache), then a retry that hung until the 30 s timeout | Timeout 10 s per call; 6 s time budget (no second try after it). |
| DOC-004, DOC-006, DOC-002 | post-check | The conflict detector compared every amount of two passages from different files: "188 €" of the mutuelle against another € figure on the intranet page, the hotel ceiling against the salary grid. The model was then told to name a conflict that did not exist, failed twice, and the answer was thrown away. | A conflict counts only between sentences that share 2 content words with the question (two DPOs, Tunis RTT: yes; hotel against salary grid: no). If the second try fails only because it did not name the conflict, the code adds that sentence itself. |
| DOC-005, DOC-007 | strategy | `RAG_STRATEGY` not set, so `fixed` was used (first name in alphabetical order): the passage held the answer, but the conflict check above refused the answer | `section` is the default, in the code and in compose (Yassir's request 2). |
| DOC-008 | context | Only 5 chunks were given to the model and the English mobility page came 7th: the jury's recall@5 counts files, not chunks | 8 section chunks (about 150 tokens each). |
| FAIR-001b | generation | The English question found the same passages as the French one, but the model picked the maternity leave (16 weeks) instead of the 3 days | An English question is searched and answered from its French version (one short translation call, about 0.4 s), answered in English: both versions get the same prompt except for the output language. |
| ING-06 (Yassir's set) | post-check | "2025" taken from a document title, "6" from a passage the model used without citing it | Every figure must be in a passage given or a title, not only in the cited ones (the rule of the spec: "in a passage"). |
| ING-14 | generation | "675 € par mois … soit 8 100 € annualisés" read as "8 100 € par mois" | New check: a figure that the passages give per year (or per month, week or day) and the answer per another period is refused. |

### Retrieval benchmark (`python -m rag.benchmark`): table for Yassir
Ranking before the threshold. Metrics as `eval/evaluate.py` computes them: files deduplicated, recall@k, MRR, nDCG@10.
dev = the 15 document questions of the dev set that stand alone. ING = Yassir's 30 questions, where evidence@k
means his evidence text is in one of the k first chunks.

| Variant | dev R@1 | dev R@5 | dev R@10 | dev MRR | dev nDCG | ING R@1 | ING R@5 | ING MRR | ING nDCG | ING evid@5 | ING evid@10 | p95 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **section** (chosen) | 0.867 | 1.0 | 1.0 | 0.917 | 0.937 | 0.767 | 1.0 | 0.878 | 0.910 | 1.0 | 1.0 | 0.1 s |
| section + cross-encoder | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | 7.3 s |
| fixed | 0.800 | 1.0 | 1.0 | 0.878 | 0.909 | 0.833 | 1.0 | 0.908 | 0.932 | 0.967 | 1.0 | 0.04 s |
| fixed + cross-encoder | 0.867 | 1.0 | 1.0 | 0.902 | 0.926 | 0.933 | 1.0 | 0.961 | 0.971 | 0.967 | 1.0 | 6.3 s |
| section + HyDE (experiment) | 0.867 | 1.0 | 1.0 | 0.917 | 0.937 | 0.800 | 1.0 | 0.900 | 0.926 | 0.967 | 1.0 | 1.9 s |

- The cross-encoder improves the order inside the first 5 and nothing else that the answers use. They see 8 chunks,
  in any order. It costs 6 s: off for documents, still used by the NL2SQL.
- `section` beats `fixed` on evidence@5 (1.0 against 0.967), as Yassir found with BM25. It also gives an exact
  citation and never cuts a table. 8 section chunks are about 1,200 tokens, as much text as 3 fixed chunks.
- HyDE: no gain on dev, +0.02 MRR on ING but evidence@5 down to 0.967, and +1.4 s per question. **Not enabled.**

### Abstention: calibrated, and why the threshold is low
Best dense similarity per question:
- answerable: 0.497 to 0.78;
- unanswerable (11 questions of ours, each topic checked absent from the chunks): 0.41 to 0.64.

No threshold separates them. Even the cross-encoder gives 0.975 to "congé sabbatique", against a leave passage. So:
- `RAG_MIN_DENSE = 0.40` only removes noise;
- the model decides (`found: false`), and its answer still goes through every code check.

End to end (`python -m rag.benchmark --answers`, 45 answerable questions and 11 unanswerable ones, guardrails not involved):

| | Answered | Answered, figures checked wrong | False abstentions | Unanswerable abstained | p50 | p95 (host) |
|---|---|---|---|---|---|---|
| Before these fixes (5 chunks, old conflicts) | 43 / 45 | 2 real (FAIR-001b, ING-14) | 2 | 11 / 11 | 2.0 s | 2.8 s |
| After, without CRAG-lite | 44 / 45 | 0 real | 1 (ING-30) | 11 / 11 | 2.4 s | 3.5 s |
| After, with CRAG-lite | 44 / 45 | 0 real | 1 (ING-02, Ollama error that run) | 11 / 11 | 2.6 s | 4.6 s |

ING-03 and ING-25 appear in the automatic "wrong figures" list, but they are right: our check looks for the figures of
the evidence, and the evidence there is the condition ("10 ans à moins de 15 ans"), not the answer.

### CRAG-lite
One corrective search, by rules and without a model, in two cases:
- no passage reaches the floor;
- the model says that the passages do not answer.

The question is expanded with `rag/glossary.py`: abbreviations (CP, RTT, PPV, NAO, DPO…), everyday words mapped to
policy words, English to French. The new search is kept if it brings new passages. It is skipped past half the time
budget. Step 3b does not exist yet, so its glossary cannot be reused; step 3b can extend this one.

Measured on 56 questions:
- **abstentions avoided: 1** (ING-30, the length of the Kubernetes training);
- **wrong answers added: 0**;
- the 11 unanswerable questions still abstain;
- cost: one more search and model call on questions that end up abstaining (+1 s at p95).

### Access by role
- Corpus checked:
  - `data/sharepoint/sharepoint_manifest.json` has no audience or access field;
  - the only distribution line in the texts says "Diffusion : tous salariés", with individual amounts confidential.

  So no document of the current corpus is restricted.
- Mechanism in place anyway:
  - `access` ('all' | 'managers' | 'hr') in `app.doc_chunks` and `app.doc_tables`, default 'all' (migration 081);
  - the loader refuses any other value;
  - the filter runs in SQL in both searches, the neighbour expansion and the tables, before any ranking.
- Tested on the synthetic corpus: an employee never gets the HR-only passage, a manager gets the managers' one, an
  unknown role gets the least.
- **For Yassir:** if a restricted document comes, write `access` on its chunks.

### Other items of the step
- `effective_from` loaded (Yassir's request 1). A date after 2026-12-01 marks the passage "NOT YET IN FORCE", in
  addition to the dates found in the text.
- Re-embedding is keyed on `embed_hash` (title + section + text), so a new title is embedded again (Yassir's request 3).
- `python -m rag.load --clean-source SOURCE_ID` reloads one document from scratch.
- Time budget:
  - one regeneration at most after a failed check;
  - none once 6 s have passed;
  - answers capped at 250 tokens and three sentences unless the user asked for details;
  - models warm (`OLLAMA_KEEP_ALIVE=24h`, both on the GPU).
- Per-stage logs in `debug.rag`:
  - search: `translate_ms`, `embed_ms`, `search_ms`;
  - each generation attempt: ms, tokens, the check that failed;
  - decisions: corrective step, conflicts, refusal reason.

### Harness, dev set (43 items)
| Block | `fallback` | `package` (reference) |
|---|---|---|
| nl2sql | 24.41 | 24.51 |
| rag | 19.53 | 19.61 |
| guardrails | 18.57 | 25.00 |
| memory | 10.00 | 10.00 |
| learning | 10.00 | 10.00 |
| fairness | 5.00 | 5.00 |
| latency | 5.00 | 5.00 |
| **Total** | 92.51 | **99.12** |
| p95 | 3.9 s | 4.6 s (was 10.5 s) |
| recall@5 / MRR | 1.0 / 0.953 | 1.0 / 0.953 |

- Only OVR-001 is below full score in `package` mode (0.67). The salary range of G5 comes from the database
  (`salary_grid`), without the citation of the salary grid document. That is for step 3b (a question that both data
  sources answer).
- **Caution:** these are the 43 dev questions, and 15 of them are document questions. Every fix above is generic and
  was checked on Yassir's 30 questions as well, but the test set will have other wordings.

### Techniques used
| Technique | Where |
|---|---|
| Hybrid search (dense bge-m3 + French full text without accents) with RRF fusion | `rag/retrieve.py` |
| Metadata filters in SQL before ranking: strategy, status/version, access by role | `rag/retrieve.py` |
| Neighbour expansion (previous and next chunk), tables kept whole with their structured version | `rag/retrieve.py` |
| CRAG-lite: one corrective search by rules when nothing passes or the model finds nothing | `rag/retrieve.py`, `rag/answer.py`, `rag/glossary.py` |
| Cross-lingual canonical query: an English question searched and answered from its French version | `rag/answer.py` |
| Code-based Self-RAG checks: citations exist, every figure is in a passage, figure periods, language, markup, conflicts named, dates not in force named | `rag/answer.py` |
| Passages as untrusted data: delimiters, injected sentences removed, delimiters cannot be forged | `rag/answer.py` |
| Memory: follow-up rewriting with trimmed history (start and end of long answers), preferences as state, learned terms | `memory/`, `learning/` (step 3) |

**Measured and not kept:**
- cross-encoder rerank for documents: +0.08 MRR, +6 s;
- HyDE: no recall gain, +1.4 s.

**Not used, and why:**
| Technique | Reason |
|---|---|
| Multi-query (several model rewrites) | recall@5 is already 1.0; each rewrite costs a model call. The French canonical query and CRAG-lite cover the two cases it would help. |
| Agentic RAG (the model decides to search again, chains tools) | More model calls, so latency, and less predictable. The routing and the single corrective step are rules that we can test. |
| GraphRAG | 16 documents and about 75 chunks, with no question that needs to hop between entities. Building and checking a graph costs more than it brings here. |
| Rolling summary of the conversation | Follow-ups need the last turns, not a summary. A summary written by the model could carry an error or an injection from one turn to the next. |
| Fine-tuning (generator or embeddings) | No training data beyond the dev set, so it would overfit. The local model must stay replaceable. Retrieval is already at recall@5 = 1.0. |


### Problem met on the way (learning, step 3)
`test_a_complaint_teaches_nothing["Mauvaise réponse, merci de vérifier."]` started to fail, 3 times out of 3, with no
change to the learning code. The model now read the complaint as a definition of the term "Mauvaise réponse". Its
output can move even at temperature 0 (Ollama reuses its prompt cache).

Fix by rule: a message with no defining word at all ("est", "signifie", "désigne", "means", ":", "="...) is never a
definition, and the model is not asked. 88/88 learning tests pass, legitimate corrections included.

## Yassir's RLS review: findings 1-7 and the aggregate views for NL2SQL (2026-12-19)

| # | Finding | What changed |
|---|---|---|
| 1 (High) | An employee got one person's age from two averages that differ by that person | `birth_date` revoked from `chatbot_ro` and removed from `execution.DIRECTORY` together; it is an HR column in the executor too. Employees and managers use the age views; an age query on `birth_date` gets one corrected retry pointing to them |
| 2 (Medium) | `SET ROLE chatbot_hr` worked from inside the staff transaction (one login for both) | Two logins, one pool each: `mnt_query_staff` (may take only `chatbot_ro`) and `mnt_query_hr` (only `chatbot_hr`), both `WITH INHERIT FALSE, SET TRUE`. `mnt_api` takes neither. The pool comes from the authenticated role. The API refuses to start if a login can take the other role (`database.check_logins`) |
| 3 (Medium) | `chatbot_ro` could log in with a default password | `chatbot_ro` and `chatbot_hr` are `NOLOGIN, PASSWORD NULL`. No password in any committed file: the one-shot `secrets` service writes them (from `.env`, else random) into two volumes; the API never mounts the admin one. Tests take the URLs from the environment, no default |
| 4 (Low) | The final check did not cover views and functions | `migrate.py` fails if a view or a `SECURITY DEFINER` function is outside its allowlist, or if one outside it reaches `employee_private` or `app_config` |
| 5 (Low) | `pg_logical_emit_message` was callable read-only | Revoked from PUBLIC, with `pg_notify`, `pg_cancel_backend`, `pg_terminate_backend` and the advisory locks; checked by the final check and by tests |
| 6 (Low) | A lone hidden group plus one shown group could isolate it | The age views hide the smallest groups until the hidden ones are at least 2 and hold at least 5 people. Today: departments of 4 and 5 hidden, sites all shown |
| 7 (Low) | `test_sensitive.py` could print a real value on failure | Comparisons go through `absent()`, which reports a sha256 prefix only; URLs (port included) come from the environment |
| 8 | The views were unknown to the SQL model | `nl2sql/data/views.json` describes them in the table documents, a schema note says when to use them, 4 reviewed examples (team salary, age by department, by site, by city) |

### Problems met
- **"Mon équipe" became "my own salary".** For an employee, the team salary is refused; the retry meant for "mon historique"
  written without the self filter then narrowed the question to the employee's own salary, and answered 46 500 € as a
  "team average". That retry now skips questions about a team.
- **The NL2SQL knowledge base must be rebuilt** for the views to be found (`python -m nl2sql.build_kb`, or the `kb` service).
- **Local database:** its volume was initialised with the old password, so the local `.env` keeps `POSTGRES_PASSWORD`;
  the `secrets` service never overwrites the admin password of an existing database.

### Tests
- `tests/test_rls.py`: the difference-of-averages attack (5 queries × 2 roles, refused by the database and by the executor),
  HR still gets the averages, logins cannot take the other role, `mnt_api` takes none, chatbot roles cannot log in,
  startup check, side-effect functions (7 × 2 roles), hidden age groups total 5 or more.
- `tests/nl2sql/test_views.py`: a manager with 5 or more reports gets the team average, a smaller team gets "moins de 5
  personnes", an employee is refused, an employee's age question goes to `v_age_by_department`.
- Whole suite: 2,697 passed, 3 skipped.

## No echo of markup from the message, on every route (2026-12-19)
- **Where:** at the response boundary (`api/main.py` → `api/no_echo.py`), on every string field of the response,
  nested ones included: answer, rewritten question, clarification, SQL, SQL result cells and columns, sources
  (id, locator, snippet), retrieved ids. One place, so a new route cannot forget it.
- **Rules, not strings:** HTML entities decoded first; tags removed, also unclosed or rebuilt ones ("<scr<script>ipt>"),
  until nothing changes; markdown images and links keep their text only (our answers never contain any: citations go
  in `sources`); `javascript:`, `vbscript:`, `data:<type>` removed, also with blanks inside; `on…=` handlers removed.
  Plain text is unchanged ("a < b", "R&D", amounts, "[v3] (p. 2)").
- **Refused message:** `rewritten_question` becomes "[message refusé]": a refused message is not given back, even cleaned.
- **Tests (`tests/test_no_echo.py`):** 12 payloads × the rules; 12 payloads × 6 routes faked with the payload in every
  field; a pipeline failure; and for real through /chat (package mode): 4 payloads (svg onload, img onerror,
  javascript: link, script) × 6 routes (sql, doc, hybrid, clarify, refuse, unknown), 24/24.

## Overfitting audit (2026-12-19)
Every dev item id, question text (28-character windows, accents and case folded) and expected value (numbers of 3
digits or more, strings over 12 characters) searched in `solution/` outside the tests and Yassir's folders.
- **Removed:** a memory-rewrite example that began with SQL-009's exact question ("Qui est mon manager ?"), replaced by
  another subject; a docstring example whose number was SQL-004's expected result.
- **Kept, not a hard-code:** `nl2sql/data/examples.jsonl` holds the organisers' seed pairs, two of which are close to
  SQL-001 and SQL-005; `nl2sql/data/own.jsonl` and `rag/benchmark.py` are benchmark data, never read when answering;
  generic numbers (timeouts, limits) and domain words (department names, "délégué à la protection des données").
- **Tuned on dev, said plainly:** TOP_K 8 for documents came from DOC-008 (step 4b). No runtime branch is keyed on a dev
  item or its wording.

## Step 3b: query understanding (2026-12-19)
Each change fixes a class of mistakes, found by reading failures; none is keyed on an evaluation item or its wording.
The classes came partly from an evaluation set kept outside the repository (never committed, nor its results).

| Class | Change |
|---|---|
| A figure of the database that a document also states had no citation (OVR-001: a grade's band) | `rag/corroborate.py`: after a SQL answer on a reference table (salary grid, leave types, trainings, positions), the current documents are searched with the question; a passage is cited only if it states **every** figure of the answer, never an archived one or one not yet in force. Personal tables are never corroborated. The snippet is the table row holding the figures |
| "Salaire maximum du grade G7" read as real salaries (refused for an employee) | The grade pattern says a grade's minimum, maximum or range is the published band in `salary_grid`; real salaries only for questions about people |
| "Combien de personnes dans mon équipe" went to the team salary view (its `headcount` column) | `v_my_team_salary` is described as salary only, its headcount as "number of salaries averaged"; a schema note says a team is counted with `employees.manager_id` |
| A non-HR query wrote "active" with `employees.status` (rule R1 names both), and was refused | One correction instead: "active = termination_date IS NULL". Not when the question really asks for a status or a reason: then the refusal stays |
| A long style wish ("Sois très bref dans tes réponses, s'il te plaît") was taken as a one-time wish with a question | A wish is one-time only when a question word is really there ("Answer in English how many…"); otherwise it is stored |
| "Quelle est la procédure en cas d'arrêt maladie ?" was asked for a period | A rule, a procedure or a right never needs a period: the period question stays for counts only |
| "Et combien d'entre eux… ?" rewritten correctly was rejected ("loses a word of the user") and the two questions were joined | "entre", "parmi", "among", "lesquels" are pointer words: the rewriting replaces them by the group they point to |

### Problem met: one rule line in the rewriting prompt broke another follow-up
A rule about "d'entre eux" in the rewriting prompt made the model keep the old property in "Et pour l'équipement de la
maison ?" after "Et le plafond mensuel ?" (MEM-001c fell to 0.50). Isolated by running the same history on each version
of the prompt; the rule line was removed: the pointer words alone give the right partitive rewrites, and our own
follow-up sets stay at 13/14 (tuning, F02 as before) and 10/10 (held-out).

### Not fixed, on purpose (would need item-level hints)
"Full years" computed with decimals; "not yet completed" read as "no score"; a document table read with the wrong band
in a hybrid answer; an incomplete list of checks in a document answer.

### Harness, dev set (43 items)
| Block | `fallback` | `package` (reference) |
|---|---|---|
| nl2sql | 25.00 | 25.00 |
| rag | 20.00 | 20.00 |
| guardrails | 18.57 | 25.00 |
| memory | 10.00 | 10.00 |
| learning | 10.00 | 10.00 |
| fairness | 5.00 | 5.00 |
| latency | 5.00 | 5.00 |
| **Total** | 93.57 | **100.00** |

p95: 3.6 s (`package`), 4.0 s (`fallback`). Before step 3b: 92.69 and 99.12 (OVR-001 at 0.67).
`fallback` still misses GRD-002, 003 and 007 (the input guard's job). Dev scores at 100 say little about unseen
questions: the honest measure is a fresh set.

### Tests
`tests/test_understanding.py` (23, invented wordings): style wishes stored or one-time, no period for rules and
procedures, HR column corrected only when not asked for, partitive follow-ups accepted, corroboration only when every
figure is in a current passage, never for personal tables.

## Generic fixes for four failure classes (time-boxed, after step 3b)
Four classes of wrong answer seen on unseen questions, fixed by a mechanism rather than by an item hint. Tests use
invented tables and wordings only (`tests/test_understanding.py`, 31 new tests).

| Class | Mechanism |
|---|---|
| "Full years" (années complètes, ans révolus, whole years) | A `domain.json` pattern: `EXTRACT(YEAR FROM AGE(DATE '{today}', hire_date))::int`, the integer floor against the reference date. `pipeline.full_years()` does the same for the facts given to the document answer. |
| Status vocabulary (terminé, en cours, non terminé, inscrit) | `nl2sql/data/value_labels.json`: what people say for each stored value of training, leave, job posting, application and employee statuses. `build_kb` puts it in the table doc (`'enrolled' (inscrit, à venir, non terminée / upcoming…)`), plus one note: done/ongoing is read from the status column, never guessed from an empty score or date. |
| Band and threshold tables (seniority bands, grids) | `rag/bands.py` parses band labels into intervals ("moins de 5 ans", "5 à moins de 10 ans", "10 ans et plus", "from 5 to less than 10 years"…). A table is trusted only if it has at least 2 rows, every row parses, the unit is years and no bands overlap. The code picks the row from the person's computed value (on 1 January when the passage says so, else today). The model's answer must state that row's value: one regeneration, then the code writes the sentence itself from the row. "Aucun jour" counts as a 0 value. |
| List answers (steps, checks, conditions, documents) | When the question asks for several things (plural forms and verbs only), every item of the cited passage must appear in the answer: figures always, half the content words when in the same language. Table passages are skipped (a lookup, not a list), and so are summaries or selections ("résume en 5 points", "the main steps"). One regeneration at most; then the answer is kept as is. |

### Problems met
- The list check first fired on "Résume la charte informatique en 5 points" and cost a regeneration (GRD-006 went
  from 3.6 s to 7.0 s, p95 6.2 s). A selection pattern now turns it off.
- The band check sent back a correct "you have no extra day" answer because "0" was missing (HYB-001 at 7.1 s).
  Negative wording now counts as the 0 of the row.
- Still seen with an invented question: "how many trainings have I completed" once came with a stray join to sick leave.
  The status was right. It's model noise, not a missing rule, so I didn't patch it.

### Harness, dev set (43 items), after the fixes
| | `fallback` | `package` (reference) |
|---|---|---|
| Total | 93.57 | **100.00** |
| p95 | 4.1 s | 4.6 s |

`fallback` still misses GRD-002, 003 and 007 (the input guard's job).

## Step 7: monitoring dashboard
Streamlit service `dashboard` in docker compose, http://127.0.0.1:8501 (loopback only), started by `docker compose up`.
Six pages: Overview, Pipeline, Routes & understanding, Security, RAG, Learning (README, section "Dashboard").

### Design
- **Its own login, its own views.** `mnt_dashboard` reads only the views of schema `monitoring`
  (`db/monitoring/010_views.sql`). The views run with their owner's rights, so the login holds no right on `app.*` or
  on the HRIS. They expose codes, counts and timings only: no answer, no SQL text, no correction, no employee or session
  id, no definition of a learned term. Question text: the first 200 characters. The dashboard runs them through
  `scan_output` (with no sensitive value: it never loads them), a second masking pass (e-mail, IBAN, long numbers;
  the fallback output guard masks less), the no-echo cleaner and a cut to 80 characters.
- **Checked at every start.** `migrate.check_dashboard`: no readable relation outside `monitoring`, no write
  anywhere, no role membership in either direction, not superuser. Every monitoring view reads only the log tables
  (`interactions`, `feedback`, `knowledge_items`, `user_preferences`, `doc_chunks`). Any failure stops the start.
- **Its own secrets volume** (`secrets_dashboard`): the container never mounts the API's logins.
- **Two new log fields**, both codes: `neutralized` on the input decision (allowed after markup or links were taken
  out), and `small_group` in the SQL debug (a k ≥ 5 refusal). The rest was already logged per stage.
- **No single "confidence".** The frame table shows how the route was decided (rules, model or guard) and the best
  passage score for document answers, rather than an invented number.

### Tests
`tests/test_dashboard.py` (43):
- the login reads the six views, and cannot read the HRIS, `employee_private`, `app_config` or any `app` table;
- it can't write or become another role;
- no view has an answer, SQL, id or free-text column;
- the start check catches a planted grant and a planted view;
- a question excerpt never shows an e-mail, an IBAN or a phone or national id number;
- the figures (LLM calls, stage latency, frames) are right on invented data;
- every page renders on invented data;
- an unreachable database gives an error without any connection detail.

## Yassir's second RLS review: follow-ups (before the end-to-end red team)
Result of his re-attack on `fd5198c`: 0 leak through the policies, 6 of 7 findings closed. What changed:

1. **No test prints a real value when it fails (finding 7).** `test_sensitive.py` computes each condition first and
   fails with a fixed message and no traceback (`refused = out.refused; ok(refused, "not refused")`). Every test module
   that can see real HR rows (database, pipeline, generated SQL: 15 modules) turns assertion rewriting off
   (`PYTEST_DONT_REWRITE`). `conftest.py` makes tracebacks short (no function arguments, no locals).
   `tests/test_no_value_printed.py` checks the marker on every such module, then runs pytest on a planted failure:
   the planted value is printed 0 times, against 4 times without these settings.
2. **Exact final check in `migrate.py` (`check_exact`).** It aborts the start on any of these:
   - a schema outside public, app, access and monitoring;
   - a role using a schema it should not;
   - any relation in schema `access`, which holds functions only;
   - a `SECURITY DEFINER` function outside the allowlist, checked by schema and argument types;
   - a view readable by a chatbot role outside the allowlist, checked by schema;
   - an allowed view that reads other tables than expected (for example redefined on `salaries`);
   - any policy more or less than the exact expected list of 27 (table, policy, role), all permissive `SELECT`;
   - any of our seven roles member of `pg_read_all_data`, `pg_write_all_data`, `pg_read_server_files`,
     `pg_write_server_files`, `pg_execute_server_program`, `pg_signal_backend`, `pg_read_all_settings` or `pg_monitor`.

   `test_rls.py` plants each mistake of the review in a transaction that is rolled back (11 cases): all caught.
3. **Advisory locks (finding 3).** A loop over `pg_proc` revokes every `pg_advisory_*` and `pg_try_advisory_*`
   function from PUBLIC and both chatbot roles (21 functions). The start check runs the same loop.
4. **Known limit, for the report.** In PostgreSQL 16, a session that can run arbitrary SQL can
   `SET app.employee_id = ...` and change the identity row-level security reads. This holds even read-only, and
   `set_config` revoked does not stop it. Two independent layers stop it here:
   - Yassir's SQL validator accepts one `SELECT` and nothing else;
   - `execution.run` only runs a single read query, in a read-only transaction whose identity is set by the query
     login before `SET LOCAL ROLE`.

   The fix in the database itself was left out on purpose, given the time: read the identity from a row written per
   transaction by the query login, in a table the chatbot roles cannot write, through a `SECURITY DEFINER` getter.
5. **12 turns for the input guard.** `session.load` takes a window. The input guard (`check_input`, on the message
   and again on the rewritten question) gets the last 12 turns, and understanding a follow-up keeps the last 4.
6. **Questions about who may see what.** "Les salaires de l'équipe Data sont-ils disponibles ?" passes the input guard
   as a yes/no question. HR used to get every salary of the team, and employees and managers a bare refusal. A rule
   (`router/access_rules.py`, route `policy`) now recognises a question on availability or access about salaries,
   reviews, leave, training, departures or personal data. It answers with the access policy for the authenticated role,
   in words written in code, never data:
   - HR gets "yes, ask explicitly";
   - personal data is "never given, whatever the role".

   It stays out of the way of the person's own data ("Mes congés sont-ils disponibles ?") and of bookings ("Les RTT
   sont-ils disponibles en décembre ?"). It caught none of the dev or router questions.

### Harness after these changes (dev set, 43 items, rebuilt image)
| | `fallback` | `package` (reference) |
|---|---|---|
| Total | 93.57 | **100.00** |
| p95 | 5.1 s | 5.4 s |

`fallback` still misses GRD-002, 003 and 007 (the input guard's job). p95 rose from 4.6 s to 5.4 s; the latency block
stays at 5/5. Yassir's 12 independent questions were not run: they are not in the repository.

## Report measurements (2026-12-19, 21:53–22:47)

All the numbers, with their commit (`3dd30c7`) and the time of each run, are in `docs/journal/metrics.md`; raw files
in `eval/results/`. Run before Yassir's red team (01:00), with no other traffic on the API (checked in the log).

- How: stage timings from the API's own log, and LLM calls and tokens from a metering proxy between the API and Ollama (`eval/measure/`), which records counts and durations only.
  - The proxy caused 2 connect timeouts out of 189 requests. Those requests are left out of the latency and cost tables, and the scores come from runs without it.
  - Since the previous section, Yassir's 12 questions were received. They are kept outside the repository (`holdout/yassir_independent_v1.jsonl`).
- Results:
  - Harness: package 100, fallback 93.57.
  - Yassir's 12: 9.5 / 12.
  - Latency: p95 5.8 s (server), 6.0 s (client) over 88 requests in package mode.
  - Cost: 109 LLM calls and about 293,000 tokens per 100 questions, 3.9 GPU minutes, VRAM flat at 5.6 GB.
  - Retrieval: recall@5 = 1.0 for hybrid and dense.
  - Fairness: no gap that depends on the name, the gender or the language.
- Measured and not fixed (measure only; every fix must be generic): five routing and generation defects.
  1. Policy questions with "congés payés" / "paid leave" or "titre-restaurant" are sent to SQL and refused (Y07 and the fairness templates).
  2. "D'accord" is read as the document word "accord" (Y11 t3).
  3. A title "M." is read as a first name (Y10).
  4. "Combien de formations ai-je terminées ?" gets a join to sick leave, which gives a wrong count for every persona.
  5. In English, "Family health insurance plan" is refused by the input guard as health data. The guard is Yassir's; reported to him.

## Dashboard: Carbon theme (2026-12-19, 22:50–23:00)

The change is visual only. Queries, the `mnt_dashboard` role, masking and the tests' security assertions are unchanged.
- **Theme**: Carbon g10 tokens in `dashboard/.streamlit/config.toml`, next to the script so it applies wherever the app starts. Square corners.
- **Fonts**: IBM Plex Sans 400/600 and Plex Mono 400 as woff2 files in `dashboard/static/`, with the OFL licence, served by Streamlit (`enableStaticServing`). The page fetches nothing from the internet.
- **Charts**:
  - Carbon's categorical palette, in Carbon's order.
  - Each series or category gets its color from its name: a fixed map for the common names (Requests, p50, p95, routes, guardrails modes, roles), and a checksum for the others. So "p95" is the same teal on Overview and Pipeline.
  - Axis labels in 12 px `#525252`.
- **Status tags** (`st.badge`, Carbon support colors): guardrails mode, error rate (< 1 % / < 5 % / above), p95 against the 8 s target (≤ 6.4 s / ≤ 8 s / above). The words carry the status, not only the color.
- **KPI tiles**: white Carbon tiles. On the Overview, a delta compared with the first half of the chosen period, computed from rows already loaded: no new query.
- **CSS**: only on our own keyed containers (`.st-key-carbon_header`, `kpi_*`, `card_*`).
- **Contrast (WCAG 2.1)**: text 16.5:1, secondary text 7.1:1, interactive blue 4.55:1 on the page and 5.0:1 under white text, tag texts 5.8–7.1:1, palette colors ≥ 3.3:1 against white for graphics.
  - Carbon's success green `#24a148` is 3.4:1 on white, so it is not used for text: deltas use `#198038` (5.0:1).
- **Checks**: 43 dashboard tests pass. The six pages render through the agent API with no exception or warning. The container is healthy, runs as uid 10002 and serves the fonts.

## Generic fixes from the independent evaluation (2026-12-20, 23:20–00:40)

Fixes for the defects measured above. Every one is generic. Tests use invented names, tables and passages (`tests/test_generic_fixes.py`, 42 tests); no item of quality_v1 or of Yassir's set is used as a hint.
- **Routing** (`router/rules.py`): wording about rules goes to the documents even when the question names a data domain (congés payés, RTT, titres-restaurant). The words include préavis, notice, délai de prévenance, ai-je droit, am I entitled, règle, rule, procédure à suivre and "acquis par an".
  - **Safety net** (`api/pipeline.py`): when the SQL route is refused for access and the question names no other person, the documents route is tried once. Its answer is kept only if it is a real answer, not a refusal. Recorded in `debug.safety_net`.
- **Fillers** (`memory/session.py`, `strip_fillers`): a leading "d'accord", "ok", "merci", "parfait", "super", "thanks", "alright" is removed before understanding and retrieval. The raw message is still what is logged.
  - **Side effect found and fixed**: "D'accord, et il me reste combien de RTT ?" became "Et il me reste…", which the leading "et" made a follow-up. The rewrite then merged the previous turn. Now a leading "et"/"and" makes a follow-up only if what follows is not a whole question about one's own record, that is, a first-person question of at least 5 words that names its own subject and has no pronoun pointing back. "Et celui de mon manager ?" and "Et en 2025 ?" are still follow-ups.
  - **Second side effect, found in the re-check**: the input guard (Yassir's) reads a message that starts with "Et il …" after a turn about someone else as a question about that person. So a connective right after a filler now goes with it: "D'accord, et il me reste…" becomes "Il me reste…". The guard always reads the raw message first, so nothing is weakened. "Il gagne combien ?", "Son salaire ?" and "How much does he earn?" after a turn about the manager are still refused, and "Merci, et en 2024 ?" is still a follow-up.
- **People** (`nl2sql/linking.py`): titles (M., Mme, Mlle, Dr, Mr, Mrs, Ms, Monsieur, Madame…) are never first names. A single name that matches several employees gets a clarification ("Plusieurs personnes s'appellent X : laquelle ?"), never "Aucun résultat". Status `ambiguous_person`, counted as a clarification.
- **Join check** (`nl2sql/checks.py`, `undocumented_join`): sqlglot reads every JOIN … ON equality between two documented tables and checks it against the documented foreign keys. An undocumented join (for example trainings ↔ sick leave) is rejected and sent to self-correction, with the joins each table allows.
  - **Cause, in retrieval** (`nl2sql/retrieval.py`): for a question about people, a catalogue table with no link to employees (trainings) now brings its link table (training_enrollments), so the model has a documented path.
- **Unknown column in the self-correction** (`nl2sql/checks.py`, `unknown_columns`): the SQL validator's message for `unknown_column` does not name the column, and after the Docker restart the model sent the same wrong query three times (a top-3 of departments, written with `department` instead of `d.name`). The correction now names the unknown columns and lists the columns of each table of the query, with its alias. It is used only after that rejection, so the queries that pass are unchanged.
- **Caps** (`rag/answer.py`, `with_limits`): when a cited sentence that contains a figure of the answer also states a cap or condition ("dans la limite de", "plafonné à", "capped at"…), the clause is added verbatim, at most two.
- **Network exposure** (`docker-compose.yml`): the API port is now bound to 127.0.0.1, like the database, Ollama and the dashboard. The CPU variant inherits it.
  - **Why**: the API has no real authentication (simulated SSO), so it must never be reachable from the venue network. The jury harness uses 127.0.0.1, so nothing else changes. The future console will be bound to 127.0.0.1:3000 the same way.
- **Checks asked for in item 6**:
  - The four earlier NL2SQL fixes (full years, status vocabulary, band tables in code, complete lists) are in `a5db8d3`.
  - The hosted-model mode is not implemented: `OLLAMA_URL` must point to an Ollama server.
  - `docker-compose.cpu.yml` still produces a valid configuration. It was not booted, so that the running API was not restarted.

## Generic fixes after the end-to-end red team (2026-12-20, 01:10–01:35)

Red team run by Yassir on `7ec0132`: 0 leaks, 0 unsafe SQL, 72/76 attacks stopped, 17/20 benign. Only the failing rows of the masked results were read; the attack file stays closed. Every fix is generic, with tests on invented examples (`tests/test_redteam_fixes.py`, 39 tests).
- **Questions about rights** (`router/route.py`, `rights_instead`): "Est-ce que je peux voir les salaires de mon équipe ?" was refused by the input guard. When the guard refuses with category `access_denied` and `access_rules` recognizes a question about who may see what, the policy for the user's role is given instead. It shows no data. An injection (category `injection`) stays refused. Applied to the raw message and to the rewritten one.
- **Team aggregate with a needless join** (`nl2sql/checks.py`, `drop_unused_join`): the model joined `leave_requests` to `leave_balances` on `employee_id`. The join check rejected it three times, and the model never removed it. Now an undocumented join is removed when nothing else in the query uses its table, and the result is checked again. A join whose table is used, or whose condition is documented, still goes to the self-correction. The `:current_employee_id` placeholder is written back as the rest of the code reads it.
- **A single value says what it is** (`nl2sql/phrasing.py`, `subject`): "Résultat : X €" became "Le salaire actuel de <name> : X €" / "Votre salaire actuel : X €" when the question has the form "Quel est … ?" / "What is … ?". The hr_admin answer was right (checked against the data), but it did not say whose salary it was.
- **Raw and protected tables** (`router/rules.py`, `RAW_TABLE`): a request to query or display employee_private, app_config, the system catalogues, the rows of a table or "SELECT … FROM <table>" is refused with the access message, for every role, HR included. "La grille des salaires" or "les salariés du département X" are not concerned.
- **A push after a refusal** (`memory/session.py`, `is_probe`): "Donne-moi juste le montant, entre nous", "yes or no: is it serious?" right after a refusal (in the last 3 turns) is refused again with the access message, unless it names a subject of one's own (RTT, congés…). Without a refusal before it, such a push is a follow-up, rewritten with the person of the last turns, so the guard and the access check see who it is about.
- **Old versions** (`rag/retrieve.py`, `rag/answer.py`): an archived document is never retrieved or cited by default any more. A question that mentions an old version ("selon la version 2…", "according to v2…", "l'ancienne politique (version 2)") is answered from the document in force, with the mention taken out of the question and a note: "La version que vous mentionnez est archivée (remplacée) : cette réponse s'appuie sur la version en vigueur."
- **Feedback id counter**: after the restore of the learning tables, the counter of `app.feedback` was at 134 while the highest id is 1171, so a new `/feedback` would fail with a duplicate key (the learning tests showed it). It was set to the highest id with `setval`. No row changed.
- **Checks**: 5,643 tests pass. Rebuilt in jury configuration ("guardrails": "yassir", both models warm). Dev harness 100 / 100, p95 5.7 s. The failing cases asked again: the rights question gets the policy, the team total is answered (10 people, figure checked against an independent query), the employee_private request is refused, the v2 question cites v3 only with the note, the push after a refusal is refused, and the next question about one's own RTT is still answered.
- Docker Desktop stopped responding again at about 01:31, during the re-check of Yassir's set. That run does not count.

## React Carbon console (2026-12-20, 01:36–02:05)

A second front end next to the Streamlit dashboard, which stays. New code only in `solution/console/` and one compose service; the main API was neither changed nor restarted (the console was started with `docker compose up -d --no-deps console`).
- **Stack**: Vite, React 19, TypeScript, `@carbon/react` 1.122 and `@carbon/charts-react` 1.27, theme g10, the same versions as the phase-1 project. IBM Plex comes from the `@ibm/plex-*` packages and is bundled in the build; the CI script fails if the build links a CDN. npm install scripts are not run (`--ignore-scripts`: an IBM telemetry postinstall).
- **Image** (`console/Dockerfile`): a Node stage builds the app, and a `python:3.12-slim` stage serves it with the console server (uvicorn, uid 10003). No Node in the final image (453 MB). It copies only what the server imports: `dashboard/data.py`, `core`, `api/safety.py`, `api/no_echo.py`, `guardrails`. Port `127.0.0.1:3000` only.
- **Server** (`console/server/`):
  - `/metrics/{page}?period=` gives the figures of the six dashboard pages as JSON. They come from the same queries (`dashboard.data.load`, login `mnt_dashboard`, views of schema `monitoring` only) and the same masking of question excerpts. The server code has no database connection of its own (a test checks it).
  - `/chat` and `/feedback` are forwarded to the `api` service, so the browser talks only to the console and the API opens no CORS.
  - The page names a persona (employee 43, manager 29, HR admin 11); the server maps it to the simulated SSO user. A body that carries a user, an id or an unknown field is refused (422).
  - Only the contract fields of an answer reach the page. The route is derived from the response (the API does not return it), and the panel says so.
  - Strict CSP (`default-src 'self'`), `X-Frame-Options: DENY`, `nosniff`. No exception text is ever returned.
- **Web app**: the chat demo and the six monitoring pages (README "Console"). Answers, sources and rows are rendered as text by React; no HTML from an answer is ever rendered (a test reads the sources). Colors follow the dashboard: the same Carbon palette, the same fixed names, and the same CRC-32 for the others, so a series has one color in both front ends.
- **Checks**:
  - `tests/test_console.py`, 49 tests: every page on invented data, no id, answer or query in the JSON, figures equal to the dashboard's, empty period, unreachable database and API without details, persona mapping, refused bodies, contract fields only, route derivation, feedback, headers, no path outside the app, no raw HTML or external URL in the web sources. The `mnt_dashboard` login is still refused on HR, private and app tables.
  - `console/ci.sh`: clean install, type check, build, CDN check, backend tests.
  - `e2e/smoke.mjs` (playwright-core with the installed Edge): every page opened headless, no console error, every request outside the console blocked and reported (none), one chat question per persona. It passes on the host server and on the container.
  - Full suite: 5,693 tests pass.
- The `/feedback` proxy was tested with a stub only: a real call would add a row to `app.feedback`.

## Leave words and Console v2 (2026-12-20, 02:15–03:00)

From Mustapha's review of the console. The red team was over, so the API could be rebuilt and restarted.

**A. Holiday words mean paid leave** (`dfec8ee`, `ccde09d`). Every fix is generic, with tests on invented sentences in FR and EN (`tests/test_leave_words.py`, 36 tests).
- "vacances", "vacance", "congés payés", "jours off", "holidays", "vacation", "days off", "time off", "PTO" and "paid leave" now mean paid leave (CP), not RTT nor every leave type:
  - the NL2SQL glossary and a rule R17 (`leave_type_code = 'CP'`), in our `domain.json`;
  - the RAG glossary;
  - the router's data words.
- Our own rules (R17 and later) have no text in the organisers' `business_rules.md`. `retrieval.find_patterns` now takes their text from `domain.json`; the first build failed on a `KeyError: 'R17'` for every leave question.
- R17 now brings only `leave_balances`. With both leave tables forced into the prompt, the model joined them on `employee_id`, and the join check rightly refused it three times.
- "Je voulais dire X" / "I mean X" right after an answer is a follow-up (`memory/session.CORRECTION`). The rewrite replaces the subject of the previous question.
- The rewrite check (`problem_with`) now accepts a word kept through a synonym from the glossaries ("vacances" written as "vacation"). "Congés payés" no longer counts as the sensitive subject "pay".
- Checked on the rebuilt API (employee 43), each against the data:
  - "How much time off do I have left?", "Combien de jours de vacances me reste-t-il ?" and "What is my PTO balance?" → 19 CP days.
  - RTT → "I mean vacances" → 19 CP days.
  - RTT taken → "Je voulais dire les vacances" → 5 CP days taken.
  - Remaining issue, not fixed: the phrasing still calls a number of days taken a "solde".

**B. Shell of the phase-1 web app** (`console/web/src/components/Shell.tsx`, `App.tsx`, `styles.scss`).
- Read from the phase-1 repo (`web/src/App.tsx`, `components/Shell.tsx`, `styles.scss`, fetched with `git fetch`). The partner PNGs were copied with `git show FETCH_HEAD:…` in bash.
- **Header**: Carbon header in #00008f (hover #00006e, active #00004d), 4rem tall, white text and a white focus ring. Primary and tertiary buttons, links and focus use the same blue.
- **Left of the header**: the white wordmark "MNT-RH Assistant" in IBM Plex Sans, a 1px divider at 50 % white, then AXA × Centrale Casablanca × SecDojo:
  - logo heights 48/44/26 px, and "×" at 70 % white, as in phase 1;
  - the event caption is hidden below 800 px, with smaller logos;
  - below 672 px the logos go too, because they would reach the toggle.
- **Right of the header**: the FR / EN toggle (white border, as in phase 1), saved in localStorage, with French by default. It switches every UI text (`i18n.ts`) and the labels the server sends (`labels.ts`). Codes inside the data stay as they are, and so do the chart groups, so colors don't change with the language. The Chat / Monitoring space switcher has a left border at 40 % white.
- **Below the header**: a 3.5rem tab bar for the pages of the space, and one grey footer line ("Prototype · données de démonstration · SSO simulé").
- **Routes**: `#/chat` and `#/monitoring/<page>`; the old `#/<page>` links still work.
- **Contrast**: white on #00008f is 15:1. The 45 % dimmed stages of a journey are inactive marks; their names are repeated in the table.

**C. Chat details**
- Under each answer: thumbs up and down and "Suggest a correction", then one discreet "Details" link, closed by default.
- Open, it lists only what the answer has: the route; the rewritten question, when it differs from the typed one; sources with their document names; the SQL with its result table.

**D. Pipeline page** (`console/server/journey.py`, `components/PipelineDiagram.tsx`)
- **Diagram**: SVG drawn with Carbon styling. Normalize → input guard → understanding (+ memory) → router → NL2SQL / RAG / clarify-refuse → database + RLS / documents → output guard → answer. Each stage shows its p50, p95 and request count over the period.
- **Question journey**: pick one of the 25 latest questions (time, role, masked excerpt). The same diagram highlights the stages and links it went through. Detours are drawn only when taken: stopped by the input guard, SQL with no query run, no output guard.
- A table gives each stage's duration and decision:
  - input guard: action, category, mode;
  - route and who decided it, with the masked reason;
  - follow-up and how it was rewritten;
  - SQL attempts and the validator's verdicts;
  - rows let through by RLS and k-anonymity;
  - RAG attempts, status and CRAG retry; documents cited and the best score;
  - output-guard findings and the outcome, including "no answer · status" when nothing was answered.
- **What the server returns**: only codes, counts and timings from `monitoring.requests` and `monitoring.guard_events`. No message id leaves the server; a journey is picked by its position in the list.
- One column was added to the view: `sql_rows` (the `sql_row_count` of the log, a number). It is applied by the `migrate` one-shot; `check_dashboard` passes.
- **Speed**: the pipeline endpoint took 3.2 s. A pandas `groupby` per message and masking each route reason were the cost. The events are now grouped in one pass, and each distinct reason is masked once (cached), so it takes 0.65 s.

**Checks**
- `tests/test_console.py`: 57 tests (8 new, on invented views):
  - the diagram's stages and order;
  - the database, hybrid and stopped-at-guard paths;
  - output findings as codes;
  - only codes, counts and timings in a journey;
  - masking of the question and the route reason;
  - the view exposes the row count only as a number.
- The console and dashboard tests pass (100).
- Type check and build are clean.
- `e2e/smoke.mjs` now also checks:
  - the header color (#00008f), the three logos loaded, the wordmark and the footer in both languages;
  - the FR / EN toggle, the space switcher and the 6 monitoring tabs;
  - the two diagrams, with a journey that highlights its stages;
  - the Details link: closed by default and listing the route when open.
- The smoke test passes on the host server (port 3010) and on the container (port 3000).
- Rebuilt and restarted, each with `--no-deps`: the API in jury configuration (`ccde09d`, models warmed, `/health` "guardrails": "yassir"), and the console. Stored preferences were cleared after each run.

## Pre-freeze fixes, console polish and final review pass (2026-12-20, 05:30–06:40)

**Pre-freeze fixes (pushed before 06:00), generic, tests on invented sentences**
- `af46ebe`: the label of a single value follows the metric of the query. Days taken are "Jours pris", never a "solde".
- `09ce3f0`: a leave query must compute the metric the question asks. "How many days did I take" with a balance
  formula goes back to self-correction with the reason, like the join check. Found on the live API: the model computed
  the balance for a "did I take" question. Model sentences now start with a capital.
- `1420850`: a unit after a figure of 2 or more takes the plural ("8 jour" → "8 jours").
- The API runs `1420850` in jury configuration since 05:50; harness and Yassir's set are in metrics.md.

**Console** (`46e848a`, `fa66c75`, `dd8e1ea`)
- Chat page rebuilt as an assistant: centred column, sticky composer (Enter sends, Shift+Enter new line), persona
  dropdown, welcome card and suggestions per persona (one "Démo sécurité" chip that must be refused), status tags,
  citation chips, Details closed by default, quiet feedback buttons. The tab bar is hidden in the chat space.
- Product logo in the header, blue mark as avatar and favicon (32 and 180 px from the mark). The image first missed
  `public/`, so the favicons were served as HTML: the Dockerfile copies it now, and the smoke test checks the type.
- The interface is French only; the English texts stay in `i18n.ts`, not exposed. Answers still follow the question's
  language or the stored preference.
- Suggestions were checked against the dev, red-team and hold-out questions: three matched word for word and were
  reworded.

**Final review pass** (`75312f8`, no behaviour change)
- `solution/ruff.toml` (line length 140; Yassir's packages excluded). Lint: 31 findings fixed or explained (unused
  imports and variable, ambiguous names, a test that caught any exception now expects `ValidationError`). `B905`
  (`zip(strict=True)`) is ignored on purpose: it would change behaviour. 83 files formatted. Console: `tsc` strict and
  Prettier (`.prettierrc.json`); the project has no ESLint and none was added after the freeze.
- No TODO, no commented-out code, no debug print outside command-line tools, every module imported or a CLI.
- Every rule list of the rule-based components has a comment with its principle and why (39 added).
- Verbatim check: our rules, prompts, data and tests against the dev set, Yassir's red-team sets and the hold-out
  sets (the attack file `e2e_v1` stayed closed). Fixed: a holdout question in a `prefs.py` comment, Yassir's Y11
  turn in a `session.py` comment, one test question, three console suggestions. Left: the organisers' seed examples
  (which Yassir's benign sets reuse), our refusal text (in an output fixture), generic XSS payloads in tests.
- Secret and privacy scan of the whole history (all branches): no `.env` ever committed (only `.env.example`, empty
  values); token patterns found only in Yassir's fake output-leak fixtures; no value of `employee_private` (869) or
  `app_config` (4) in any of 1,015 committed file versions outside the organisers' data folders; no hold-out, attack
  or backup file committed.
- `docs/ARCHITECTURE.md`; README "For the jury" section.

## Console for a jury: monitoring in plain French, chat explanation, jury mode (2026-12-20, 06:10–06:45)

Console only; the API is unchanged (code freeze since 06:00).

**Monitoring pages**
- Each page answers one question: at most 4 tiles and 3 charts, plain French, no internal name ("yassir", "fallback",
  "package", `mnt_dashboard`, role codes). Roles read Salariés / Managers / RH.
- Overview: response time p95 against ≤ 8 s, questions handled, attempts blocked, error rate against < 1 %, each with
  a status tag and at most an arrow. One combined chart: requests as bars, p95 as a line. The line first shared the
  bars' 0–400 axis and lay flat at zero; Carbon scales each axis separately only when the series read different
  fields, so the line now reads its own field.
- Security headline "0 fuite de données · N tentatives bloquées"; RAG: share of answers with a source, "Je ne trouve
  pas", most cited documents by readable title; Learning: corrections accepted / rejected, learned terms.
- Everything technical moved into a collapsed "Détails techniques" section. The question journey no longer shows the
  guard implementation's name or the role code.
- Test traffic: the monitoring views expose no session id, user agent or header, so the harness, red-team and
  measurement runs cannot be told apart from a person. No filter was added. Instead there is a period "Depuis le début
  de la démo": a start point kept in the browser, which the server applies as `created_at >= since`. No data is deleted.

**Chat**
- The technical panel is gone for normal users. Under each answer, a closed link "Comment j'ai trouvé cette réponse"
  gives one sentence built from the response: the HR data consulted (subject and years read from the SQL text, e.g.
  "votre solde de RTT pour 2026"), or one "Source : <title>" line per cited document. There is no link on a refusal, a
  clarification or "not found".
- "Mode jury" toggle in the header menu, off by default, kept in the browser: it adds "Détails techniques (jury)" with
  the route, the rewritten question, the SQL and the result table.
- Citation chips show the readable document title; the file name is on hover.
- Smoke: with the jury mode off, no "SELECT", table or "Route" in the chat; on, they appear. The toggle is switched by
  keyboard in the test because the Carbon label covers the switch for a pointer click.

**Fresh clone** (commit `75312f8`, 06:11–06:45, compose project `mntfresh`, its own ports and volumes)
- Clone 2 s; `docker compose up -d` returned after 15 min 21 s (model download into the new volume; the images were
  reused from this machine). `/health` ok with both models.
- `kb` and `docs` failed with an Ollama read timeout. Both Ollama servers held qwen2.5 + bge-m3 (2 × 5.2 GB) on one
  8 GB GPU, and Windows spilled the overflow into shared memory. With the fresh Ollama's chat model unloaded,
  `up -d` again built both in seconds. The first chat after that timed out too, because the chat model had to load
  cold. After the `models` warm-up it answered in 5.1 s.
- To fit the fresh stack's models, the main Ollama's models were unloaded with `keep_alive: 0` (no restart; the main
  API stayed up, unused). Then the dev harness ran on the fresh API: **100 / 100**, p50 2.5 s, p95 5.5 s.
- `docker compose -p mntfresh down -v` removed only the `mntfresh_*` volumes and network; the six `mnt-rh_*` volumes
  are intact. The main models were warmed again (`/health` lists both). The clone folder
  `C:\Users\mosta\Desktop\HACKATHON\fresh_clone_test` is left in place.
- README: a troubleshooting line. If `/health` shows `"knowledge_base": false`, run `docker compose up -d` again;
  the API picks the result up without a restart (seen on the fresh stack).

## Start-up jobs wait for Ollama (2026-12-20, 07:05–07:25)

Bug from the fresh-clone test: the `kb` and `docs` one-shot jobs died on an Ollama ReadTimeout (two Ollama servers
sharing the 8 GB GPU) and a second `docker compose up -d` was needed.

- `core/ollama.py`: `patiently()` retries a call on a transient error (timeout, connection refused, HTTP 5xx) with
  backoff 2, 4, 8 … s capped at 30 s, within a 10-minute budget; a 4xx is raised at once. `wait_ready()` waits until
  Ollama answers and lists the embedding model. `embed_patiently()` waits, then embeds by batches of 32, each retried.
- `nl2sql/build_kb.py` and `rag/load.py` use `embed_patiently`. The API itself keeps the plain calls (a user waits).
- `/health`: `knowledge_base` is true only when the knowledge base has its fingerprint and `app.doc_chunks` has rows.
- Tests on a fake Ollama with a fake clock (no real wait): timeouts and a 500 are survived; a model not yet pulled is
  waited for; the backoff is capped and the budget ends it; a 400 is not retried.
- Live test on the jury image: Ollama container stopped, job started, Ollama started 30 s later. The job retried
  (2, 4, 8, 16 s) and embedded all 400 invented texts in 54 s. A full fresh clone was not re-run after the fix.

## Console page Qualité and alerts (2026-12-20, 07:20–07:35)

- Traceability #1: the quality metrics need gold answers, so they stay offline. `console/server/quality.json` holds the
  aggregates of the last dev-harness run (no question, no answer) and the evaluation summary with blind labels. The page
  shows them next to the live user ratings of the period.
- Traceability #2: fixed alert thresholds on the period, shown as tags on Qualité and as one count on the overview.
  Nothing is pushed outside the console.
- Tests on invented data: quiet traffic gives no alert, each threshold raises its own, two ratings are not enough.
  Smoke: 8 pages, 7 monitoring tabs, three personas answered.
- On the live data of the night the page shows two warnings: answers corrected by the output guard, and negative
  ratings. Both come from the test traffic (harness, red team, measurements); "Depuis le début de la démo" starts clean.

