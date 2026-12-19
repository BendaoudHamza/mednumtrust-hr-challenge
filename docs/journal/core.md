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
