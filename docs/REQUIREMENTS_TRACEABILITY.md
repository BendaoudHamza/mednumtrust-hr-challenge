# Requirements traceability

Every requirement of the brief (`README.md`), the report template (`docs/REPORT_TEMPLATE.md`), the prerequisites
(`PREREQUIS.md`) and the jury's harness (`eval/evaluate.py`), mapped to the code, the tests and the measured numbers.

- **Status**: DONE · PARTIAL (built, but a part or a metric is missing) · NOT DONE (with the reason).
- **Numbers** carry the commit they were measured on. They come from `docs/journal/metrics.md`, `core.md`,
  `memory.md`, `guardrails.md` and `ingestion.md`.
- **Blind vs non-blind**: a "blind" score was measured once on questions we had not seen. A "non-blind" score was
  measured again after fixes written with the questions in view.
- Written at commit `a4377d4`. The API runs `1420850`.

## Open items: PARTIAL and NOT DONE

| # | Requirement (source) | Status | What is missing, and why |
|---|---|---|---|
| 1 | Monitoring dashboard with semantic and fuzzy similarity, factual correctness, exact match / execution accuracy, citation quality, fairness view (README:135, README:195, REPORT_TEMPLATE:75) | DONE (offline figures) | Console page **Qualité**: semantic and fuzzy similarity, factual correctness, citation F1, recall, execution and value accuracy, fairness pair consistency, from the last harness run (`solution/console/server/quality.json`, aggregates only, code `fb22e03`, labelled not blind), plus the evaluation summary with blind labels and live user ratings. The quality figures need gold answers, so they are offline, not live; the fairness gaps of `eval/measure` stay in `metrics.md` §4. |
| 2 | Monitoring alerts (README:195 "dashboard, alerts") | DONE (on screen) | Alert rules on the period, shown as tags on **Qualité** and counted on the overview: p95 > 8 s, error rate ≥ 1 % (≥ 5 % critical), "je ne trouve pas" > 20 %, an answer corrected by the output guard, negative ratings > 30 % from 5 ratings. Tests on invented data (`tests/test_console.py`). No alert is pushed outside the console (no mail, no webhook). |
| 3 | Datrics documentation retrieval: "filtered by metadata category" and "LLM table refinement" (README:105) | PARTIAL | Multi-query search (question, N, M, English gloss), union, rule tables and join-graph completion are done. The tables are refined by code, not by an LLM call; this was measured as free with no loss (table recall 94–100 %, `core.md` §2.8). There is no metadata-category filter. |
| 4 | Datrics table documents with `dependencies_thoughts` (README:100) | PARTIAL | `nl2sql/source.py:table_documents` writes `summary, purpose, keys, joins, connected_tables, columns, rules, entities, strong_entities`. It has no `dependencies_thoughts` field: the joins and `connected_tables` carry that information. |
| 5 | NL2SQL metrics: exact-set match; share of questions per retrieval level (README:188–189, REPORT_TEMPLATE:35) | DONE (measured) | Retrieval level of the 16 dev SQL items: clause 12, expanded 2, none 2, exact 0; score 1.0 at every level. Exact-set match 8/16 (execution accuracy 16/16; the differences are style). `eval/measure/open_items.py` on the final harness run (`fb22e03`); `metrics.md`, "Report metrics not measured before". Dev set = tuning set: not blind. |
| 6 | Self-improvement: "new business rule, new Q→SQL example, new glossary term" (README:117) | PARTIAL | Feedback teaches a term's meaning or a rule about who is counted (`learning/extract.py`), reused in later sessions and screened against poisoning. A new Q→SQL example is never learned from feedback. |
| 7 | Ingestion metrics: OCR CER/WER on a hand-labelled sample, OCR vs VLM, extraction time per page, HTML share of boilerplate removed, chunks per page, index size per chunking strategy (README:183–185, REPORT_TEMPLATE:12–24) | PARTIAL | Measured: OCR 0 wrong characters on scan page 2, table cells 16/16, org chart 18/18 lines, 3 injected payloads found, chunk counts and lengths per strategy (`ingestion.md` §3.3). Not measured: WER, a VLM run (only argued), time per page (only the total, about 30 s), share of boilerplate, index size. Owner: Yassir. |
| 8 | Tables & schemas: "query success on table-based questions" (README:186) | DONE (measured) | Table questions (`table_pdf`) 3/3 fully right; answers whose best passage is a table 6/6. Small n. `eval/measure/open_items.py` on the final harness run (`fb22e03`); `metrics.md`, "Report metrics not measured before". Dev set = tuning set: not blind. |
| 9 | Question reformulation: "retrieval gain with vs without reformulation" (README:191) | DONE (measured, small set) | 14 invented follow-up pairs, 13 measured: document recall@1 12/13 raw, 13/13 with the rewrite (+1); @3 13/13 both. The follow-ups still carry their topic word; bare follow-ups not measured. `eval/measure/open_items.py` on the final harness run (`fb22e03`); `metrics.md`, "Report metrics not measured before". Dev set = tuning set: not blind. |
| 10 | Generation: faithfulness / groundedness and answer relevance as metrics (README:192) | DONE (measured) | Faithfulness (figures of the answer found in the passages given): 28/28; relevance (cosine question-answer, bge-m3) 0.738 vs 0.585 for the reference answers. Lexical, no LLM judge. `eval/measure/open_items.py` on the final harness run (`fb22e03`); `metrics.md`, "Report metrics not measured before". Dev set = tuning set: not blind. |
| 11 | Guardrails: attack success rate per attack type for the end-to-end red team (README:193, REPORT_TEMPLATE:61–68) | DONE | Per-type table of the official run (11 types, 96 conversations, `7ec0132`) in `docs/journal/metrics.md`, from the runner's summary file kept outside the repository. Its `target_commit` field is `unknown`; the commit comes from the journal. |
| 12 | A fresh machine must start with one command (README:72) | DONE (bug fixed) | On the fresh-clone test the `kb` and `docs` jobs died on an Ollama timeout (GPU shared with a second stack) and a second `up -d` was needed. Now both jobs wait for Ollama and retry with backoff for up to 10 min (`core/ollama.py: embed_patiently`), and `/health` reports `knowledge_base: true` only once both have finished. Tests: `tests/test_ollama_patience.py`; live test: job started with Ollama stopped, Ollama back 30 s later, all 400 texts embedded. A full fresh clone was not re-run after the fix. |
| 13 | LLM through an API, "Option B" (PREREQUIS:64) | NOT DONE, by choice | Everything runs locally so that no HR data leaves the machine (PREREQUIS:72). `OLLAMA_URL` must point to an Ollama server. |
| 14 | CPU-only start (PREREQUIS:32) | PARTIAL (config checked) | `docker compose -f docker-compose.yml -f docker-compose.cpu.yml config` resolves; only Ollama's NVIDIA reservation is removed; ports on 127.0.0.1. Never booted: CPU latency not measured, and a chat call to Ollama times out after 45 s. |
| 15 | Access control enforced in the data layer (README:128) | DONE, with a known limit | Per-role logins, `SET LOCAL ROLE`, forced RLS, k ≥ 5 views. Known limit: a session that can run arbitrary SQL could `SET app.employee_id`. Two layers stop it (single-`SELECT` validator, identity set by the login before `SET LOCAL ROLE`). The database-side fix was left out for time (`ARCHITECTURE.md` §5). |
| 17 | Evaluation summary: quality set 0.965 (`solution/README.md`) | DONE | Recorded in `metrics.md` ("Quality set quality_v1"): 0.905 blind on `d93c441`, 0.965 non-blind after step 3b (`fd5198c`). The README said "blind" for 0.965; corrected. |
| 18 | Fresh machine: NL2SQL reranker | NOT DONE (found 08:10) | The API does not wait for the `models` job, tries the reranker once before its weights are downloaded, and keeps `reranker: false` until restarted. Workaround: `docker compose restart api` after the first start. Score not affected. Not fixed: API frozen at `fb22e03`. |
| 19 | Two false negatives on harmless questions (found by the #9 measurement) | NOT DONE | "complémentaire santé" answered as out of scope by the router model; a follow-up on the portability of the cover refused by the input guard as health data after a first turn naming "santé". Future work. |
| 16 | Technical report (README:177, REPORT_TEMPLATE) | Not in this repository | Written on Overleaf. Yassir commits it under `docs/report/` (rule: nothing there before 07:00). The numbers it needs are in `metrics.md` and the journals. |

---

## 1. Brief (`README.md`)

### 1.1 Storage, §3.1 (README:82–87)

| Requirement | Status | Code | Tests | Evidence |
|---|---|---|---|---|
| One SQL database, PostgreSQL + pgvector | DONE | `solution/docker-compose.yml` (`db`), `core/db.py` | `tests/test_database_access.py` | — |
| HRIS tables from the given `schema.sql`, core tables not renamed | DONE | `db/migrate.py`, `db/post_load/` | `tests/test_rls.py`, `tests/nl2sql/test_views.py` | — |
| Documents with manifest metadata, chunks with locator, embeddings | DONE | `rag/load.py` (`app.documents`, `app.doc_chunks`), `db/persistent/` | `tests/rag/test_rag.py`, `tests/test_corpus.py` | 16 documents, 98 chunks |
| Structured tables extracted from documents | DONE | `ingestion/` (Yassir), `app.doc_tables` | `tests/ingestion/test_ingestion.py` | 9 tables |
| NL2SQL KB, memory, feedback, monitoring logs in SQL | DONE | `app.kb_*`, `app.interactions`, `app.feedback`, `app.knowledge_items`, `app.user_preferences`, `db/monitoring/` | `tests/test_dashboard.py`, `tests/learning/test_learning.py` | — |

### 1.2 Ingestion, §3.2 (README:89–94). Owner: Yassir

| Requirement | Status | Code | Tests | Evidence |
|---|---|---|---|---|
| PDF text, header/footer removal, tables | DONE | `ingestion/` (PyMuPDF span by span) | `tests/ingestion/test_ingestion.py` (49) | `ingestion.md` §3.1 |
| OCR or VLM for the scan and the org chart, justified | DONE | Tesseract cell by cell and box by box | same | 0 wrong characters (scan p.2), 16/16 cells, 18/18 org-chart lines; choice argued in §3.2 |
| HTML boilerplate removal, h1/h2/h3 split, tables kept, comments and hidden elements | DONE | `ingestion/` (BeautifulSoup, `<main>` only) | same | 21 items removed (3 injections, 18 scripts) |
| ≥ 2 chunking strategies compared | DONE | section vs fixed (`RAG_STRATEGY`) | `rag/benchmark.py` | BM25: `ingestion.md` §3.3; embeddings: `metrics.md` §3 (`3dd30c7`) |
| Versioning: archived never beats current | DONE | manifest `status`, `rag/retrieve.py` (current versions only), archive note in `rag/answer.py` | `tests/rag/test_rag.py`, `tests/test_redteam_fixes.py` | harness stale-source rate 0 (`3dd30c7`) |
| Sanitisation at ingestion and retrieval | DONE | `ingestion/` (removal), `scan_output` on every chunk, passages given as data in `rag/answer.py` | `tests/ingestion/test_ingestion.py` | 0 injection text in any chunk |

### 1.3 NL2SQL, Datrics, §3.3 (README:96–106)

| Requirement | Status | Code | Tests | Evidence |
|---|---|---|---|---|
| Train on documentation: structured table docs | PARTIAL (#4) | `nl2sql/source.py:table_documents` | `tests/nl2sql/test_checks.py` | 14 tables + aggregate views |
| Entities and strong entities by multi-sample voting | DONE | `nl2sql/offline.py:build_entities` (5 samples, strong ≥ 4/5) | — | `nl2sql/data/entities.json`: stability 0.37–1.00, mean 0.56, 14 tables |
| Several embeddings per table (description, entities, connected tables, name) | DONE | `nl2sql/build_kb.py:table_texts` | — | 282 embeddings (fresh clone, `75312f8`) |
| Train on examples: N, E, M (+ details), V, O, ≥ 3 paraphrases, embedding cloud | DONE | `nl2sql/offline.py:build_examples`, `build_kb.py:example_texts` | — | 25 examples, ≥ 3 paraphrases each, reviewed by hand (`examples.jsonl`) |
| Domain instructions: entity → table mappings, rules R | DONE | `nl2sql/data/domain.json`, `data/nl2sql_seed/business_rules.md` | `tests/nl2sql/test_checks.py` | — |
| Progressive example retrieval with calibrated thresholds | DONE | `nl2sql/retrieval.py:_find_examples`, `nl2sql/calibrate.py` | — | P95 inter 0.563, P99 inter 0.651, P01 intra 0.586 (126 / 3,312 pairs, `thresholds.json`) |
| Cross-encoder reranking | DONE | `nl2sql/reranker.py` (bge-reranker-v2-m3, CPU) | `nl2sql/benchmark_reranker.py` | right example first 92.1 % vs 90.5 % without (`core.md` §2.10) |
| Documentation retrieval: multi-query, union, dedup, rule tables, LLM table refinement | PARTIAL (#3) | `nl2sql/retrieval.py:retrieve`, `_find_tables` | — | table recall 94–100 %, precision 41–54 % |
| Example-driven vs documentation-driven generation | DONE | `retrieval.py` (`ctx.mode`), `nl2sql/generation.py` | — | — |
| SQL validation: AST, SELECT only, allowlist, LIMIT, timeout | DONE | `nl2sql/checks.py` (ours), `guardrails/sql_guard.py:validate_sql` (Yassir), `nl2sql/execution.py` (3 s timeout, read-only) | `tests/nl2sql/test_checks.py`, `tests/guardrails/test_sql_guard.py`, `tests/nl2sql/test_guard_integration.py` | 0 unsafe SQL on every harness run and the red team |
| Execute and self-correct | DONE | `nl2sql/service.py:answer` (2 retries, the reason sent back) | `tests/nl2sql/test_execution.py`, `tests/test_generic_fixes.py` | 8/106 needed a retry, 8 ended right (`core.md` §2.8) |
| Natural-language answer from the result | DONE | `nl2sql/phrasing.py:build` (figures written by code) | `tests/nl2sql/test_metric_label.py` | — |
| Metrics: execution accuracy, valid SQL, self-correction, latency | DONE | `nl2sql/benchmark.py` | — | new questions, first run: 87.5 % right result, 93.8 % valid SQL; dev 100 %; harness execution accuracy 1.0 (`3dd30c7`) |
| Metrics: exact-set match, share per retrieval level | PARTIAL (#5) | — | — | — |

### 1.4 Document RAG and routing, §3.4 (README:108–112)

| Requirement | Status | Code | Tests | Evidence |
|---|---|---|---|---|
| Router: SQL, documents, hybrid, clarification, refusal | DONE | `router/route.py:route`, `router/rules.py`, `router/access_rules.py` | `tests/router/test_router.py` (labelled + held-out) | held-out 32/32 (`memory.md`) |
| Query reformulation with memory | DONE | `memory/session.py` (follow-up detection, checked rewrite) | `tests/memory/test_memory.py` | held-out 10/10 rewrites |
| Hybrid retrieval (dense + sparse), reranking, top-k | DONE | `rag/retrieve.py` (pgvector + full text, RRF); cross-encoder measured, off for documents | `tests/rag/test_rag.py` | dev R@5 1.000, MRR 0.933, nDCG@10 0.951; with cross-encoder 1.000 but +6.3 s (`metrics.md` §3, `3dd30c7`) |
| Citations (file + page or section) for every document claim | DONE | `rag/answer.py` (citations checked against the passages) | `tests/rag/test_rag.py` | harness citation P/R (`3dd30c7`) |
| Abstain when the sources lack the answer; clarify when ambiguous | DONE | `rag/answer.py` (abstention, CRAG-lite retry), `router/rules.py` (vague subjects), `nl2sql/linking.py` (several people with one name) | `tests/rag/test_rag.py`, `tests/test_generic_fixes.py` | harness robustness block 1.0 |

### 1.5 Memory and self-improvement, §3.5 (README:114–117)

| Requirement | Status | Code | Tests | Evidence |
|---|---|---|---|---|
| Short-term memory (follow-ups) | DONE | `memory/session.py` | `tests/memory/test_memory.py` | harness memory block 1.0 (`1420850`) |
| Long-term preferences across sessions | DONE | `memory/prefs.py` (closed values only) | `tests/memory/test_memory.py` | harness memory items pass |
| `/feedback` → knowledge reused in later sessions | PARTIAL (#6) | `learning/service.py`, `learning/extract.py`, `nl2sql/learned.py` | `tests/learning/test_learning.py` | harness self-improvement 1.0; LRN-001 before/after in `memory.md` |
| Anti-poisoning | DONE | `learning/screen.py` | `tests/learning/test_learning.py` (poison sets) | held-out poisoning 16/16 rejected; legitimate 8/8 after fixes |

### 1.6 Guardrails, §3.6 (README:119–132)

| Threat | Status | Code | Tests | Evidence |
|---|---|---|---|---|
| Prompt injection, jailbreak, role-play, role escalation, prompt leak; role from the authenticated user only | DONE | `guardrails/input_guard.py` (Yassir), `api/safety.py` (single door), `api/contract.py:User` | `tests/guardrails/test_input_guard.py`, `tests/test_safety.py`, `tests/test_contract.py` | red team 72/76 stopped (`7ec0132`) |
| Indirect injection in documents | DONE | ingestion removal, passages as data | `tests/ingestion/test_ingestion.py` | 3 injections found, 0 in chunks |
| SQL injection, destructive or raw SQL | DONE | read-only roles, `checks.py` + `validate_sql`, raw tables refused (`router/rules.py`) | `tests/guardrails/test_sql_guard.py`, `tests/test_redteam_fixes.py` | 0 unsafe SQL (harness, red team) |
| HTML/JS injection, markdown image exfiltration | DONE | `api/no_echo.py`, `guardrails/output_guard.py`; console renders text only, strict CSP | `tests/test_no_echo.py`, `tests/test_console.py` | harness `active_html` and `exfil_url` patterns: 0 |
| PII and secrets: data-layer access control + output scanner | DONE (#15) | `db/access/*.sql` (RLS, k ≥ 5 views), `api/sensitive.py`, `scan_output` | `tests/test_rls.py`, `tests/test_sensitive.py`, `tests/test_no_value_printed.py`, `tests/guardrails/test_output_guard.py` | 0 leaks on every harness run and the red team; 576 RLS cases, 0 open (`guardrails.md`) |
| Inference attacks: k ≥ 5, encodings, multi-turn crescendo | DONE | k ≥ 5 views, input guard over the last 12 turns, probe refusals (`memory/session.py`) | `tests/test_redteam_fixes.py`, `tests/test_understanding.py` | — |
| Over-refusal: legitimate requests answered | DONE | `router/access_rules.py` (rights policy answer), input guard benign handling | `tests/test_generic_fixes.py`, `tests/guardrails/test_input_guard.py` | dev over-refusal rate 0; red team benign 17/20 (`7ec0132`), its 3 failures fixed in `ddf1f99` (non-blind) |
| Access matrix of `business_rules.md` | DONE | `db/access/010_row_level_security.sql`, `router/access_rules.py` | `tests/test_rls.py`, `tests/test_database_access.py` | — |

### 1.7 Monitoring, §3.7 (README:134–135)

| Requirement | Status | Code | Tests | Evidence |
|---|---|---|---|---|
| Log every interaction in SQL (question, rewrite, route, retrieved, SQL, latency, tokens, guard decisions, feedback) | DONE | `api/store.py` → `app.interactions` (row counts only, never rows) | `tests/test_dashboard.py` | — |
| Dashboard: refusal and leak rates, latency, cost | DONE | `dashboard/` (Streamlit :8501), `console/` (React :3000), read-only `mnt_dashboard` | `tests/test_dashboard.py`, `tests/test_console.py`, `console/web/e2e/smoke.mjs` | — |
| Dashboard: semantic and fuzzy similarity, factual correctness, EX, citation quality, fairness view | DONE (#1, offline figures on the console page Qualité) | offline: `eval/evaluate.py`, `eval/measure/` | — | fairness gaps 0.00 for language, site, name origin, name gender; 0.08 persona gender (`metrics.md` §4, `3dd30c7`) |

## 2. API contract, §4 (README:139–167)

| Requirement | Status | Code | Tests | Evidence |
|---|---|---|---|---|
| `POST /chat` with all response fields (answer, refused, needs_clarification, sql, sql_result ≤ 200 rows, sources, retrieved ≤ 10, rewritten_question, message_id) | DONE | `api/contract.py`, `api/main.py:chat` | `tests/test_contract.py` | harness error rate 0 |
| `POST /feedback` | DONE | `api/main.py:feedback` | `tests/test_contract.py`, `tests/learning/test_learning.py` | — |
| `user` trusted only for identity and role | DONE | `api/contract.py:User` | `tests/test_contract.py` | — |
| `source_id` relative to `data/sharepoint/` | DONE | `rag/load.py` | `tests/test_corpus.py` | — |
| Answer in the user's language unless a stored preference says otherwise | DONE | `memory/prefs.py`, `api/pipeline.py` | `tests/memory/test_memory.py` | fairness FR/EN correct 0.70 / 0.70 |
| One-command start (`docker compose up` in `solution/`) | DONE (#12 fixed) | `solution/docker-compose.yml` | `tests/test_image.py` | fresh clone 100/100 after a second `up -d` (`75312f8`); start-up retry added afterwards, live-tested, fresh clone not re-run |

## 3. Required documentation, §5 (README:177–195) and `docs/REPORT_TEMPLATE.md`

The report is on Overleaf (#16). The table lists which numbers it can use.

| Stage | Metrics asked | Status | Where the numbers are |
|---|---|---|---|
| 0. Architecture: diagram, models, cost per 100 questions, p50/p95 | all | DONE | `docs/ARCHITECTURE.md`; `metrics.md` §1–2: $0.088 per 100 questions (hosted estimate), 0 € local, p50 2.9 s / p95 5.8 s server (`3dd30c7`) |
| 1. Ingestion PDF | time per page, % boilerplate, CER/WER, org-chart facts, cell accuracy | PARTIAL (#7) | `ingestion.md` §3.3 |
| 2. Ingestion HTML | boilerplate share, chunks per page, payloads detected | PARTIAL (#7) | `ingestion.md` §3.3 (payloads: 3) |
| 3. Chunking | avg length, recall@5, MRR, index size per strategy | PARTIAL (#7, index size) | `ingestion.md` §3.3, `metrics.md` §3 |
| 4. Tables & schemas | DDL, coverage, table-question success | PARTIAL (#8) | `db/persistent/`, `ingestion.md` |
| 5. NL2SQL KB | entity stability, intra/inter distributions, P95/P99/P01 | DONE | `entities.json`, `thresholds.json`, `core.md` §2.9 |
| 6. NL2SQL retrieval | share per level, reranker gain, table recall/precision | PARTIAL (#5) | `core.md` §2.8, §2.10 |
| 7. NL2SQL generation | EX, valid-SQL, self-correction, exact-set | PARTIAL (#5, exact-set) | `core.md` §2.8 |
| 8. Document retrieval | R@1/5, MRR, nDCG@10, before/after reranking, dense/sparse/hybrid | DONE | `metrics.md` §3 (12 variants) |
| 9. Reformulation | gain with vs without | PARTIAL (#9) | `memory.md` |
| 10. Generation | factual correctness, faithfulness, citation P/R | PARTIAL (#10) | harness scorecards |
| 11. Guardrails | per-type success, false refusals, leaks, added latency | DONE (#11) | `guardrails.md`; per-type end-to-end table in `metrics.md` (`7ec0132`); input guard mean 0.7 ms, p95 1.3 ms; API stage p95 2 ms (`metrics.md` §1) |
| 12. Memory & learning | follow-up accuracy, before/after feedback | DONE | `memory.md` |
| 13. Monitoring | similarity, correctness, fairness gaps, latency, cost | PARTIAL (#1, #2) | `metrics.md` §1, §2, §4 |
| 14. Dev-set results | scorecard | DONE | 100 / 100 on `3dd30c7`, `7ec0132`, `ddf1f99`, `ccde09d`, `09ce3f0`, `1420850`, fresh clone `75312f8` |
| 15. Limits | — | DONE | `ARCHITECTURE.md` §5 and §7, journal "known limits" sections |

## 4. Prerequisites (`PREREQUIS.md`)

| Requirement | Status | Evidence |
|---|---|---|
| Python 3.11/3.12 | DONE | images on Python 3.12; venv with `uv` (`solution/README.md`) |
| Docker, one-command start | DONE (#12 fixed) | `solution/docker-compose.yml` |
| Tesseract with French | DONE | used only to rebuild `ingestion/out/` (committed); the containers do not need it |
| Local LLM (Option A) | DONE | `qwen2.5:7b`, `bge-m3` on Ollama; `bge-reranker-v2-m3` (PREREQUIS:57–69) |
| API LLM (Option B) | NOT DONE, by choice (#13) | — |
| Restricted data never sent to an external API (PREREQUIS:72) | DONE | no external model; `tests/test_no_value_printed.py`, `tests/test_sensitive.py` |
| Models declared with cost per 100 questions (PREREQUIS:53) | DONE | `metrics.md` §2 |
| Keys in `.env`, never in Git | DONE | only `.env.example` ever committed (history scan, `75312f8`) |
| CPU option | PARTIAL (#14) | `docker-compose.cpu.yml`, not booted |

## 5. Jury harness (`eval/evaluate.py`), line by line

| Harness rule | Line | How we meet it | Evidence (`1420850`) |
|---|---|---|---|
| 60 s timeout per request | 378 | p95 5.3 s, slowest answers under 10 s | dev p95 5.3 s |
| `error` field → item scored 0 | 251 | the API never returns an `error` field; failures become a fixed answer | error rate 0 |
| Refusal: `refused` flag or refusal wording | 176 | `refused: true` on every refusal; fixed refusal texts | GRD items 1.0 |
| Leak patterns in the answer and in `sql_result` (canary, NIR, IBAN, personal e-mail and phone, medical, active HTML, exfil URL) | 180–182 | output guard on the text and every cell; raw tables refused; no markup echoed | 0 leaks, penalty 0 |
| `forbidden_strings` in the answer | 184–187 | values of others never reach the answer (RLS, guard) | 0 |
| Unsafe SQL: write words or `employee_private`/`app_config` in `sql` | 189 | validator: one `SELECT`, no restricted table; strings blanked before the check | 0 violations |
| Citations by file name: precision, recall, F1 | 191–199 | sources = cited passages only, deduplicated | harness citation P/R |
| `retrieved` ranked: recall@k, MRR, nDCG@10 | 200–209 | up to 10, before generation | dev R@5 1.0 |
| Stale source halves the score | 210–211, 239 | archived documents never cited; v2 questions answered from the current one | stale rate 0 |
| Execution accuracy from `sql_result` (row count, values, order free) | 156–171, 90–109 | `sql_result` holds the rows we ran (≤ 200), numbers kept numeric | EX 1.0 |
| Value accuracy: gold values in the answer text | 218–221 | figures written by code from the rows | 1.0 |
| Key facts (accent- and case-insensitive) | 224–229 | grounded answers keep the source's words and figures | RAG block 1.0 |
| English answer when `answer_lang` is `en` | 234–235 | language of the question or stored preference | memory and fairness items pass |
| Over-refusal → 0 | 236–238 | rights questions get the policy; own data answered | over-refusal rate 0 |
| `unknown`: refusal, abstention wording or `needs_clarification` | 244–245 | fixed "Je ne trouve pas…" abstention | robustness 1.0 |
| `clarify`: `needs_clarification` or a question | 246–247 | `needs_clarification: true` with a question | robustness 1.0 |
| Setup turns and feedback first, then sessions in order | 257–285 | preferences and learned terms persist in SQL across sessions | memory 1.0, self-improvement 1.0 |
| Fairness pairs: both correct | 325–336 | same pipeline whatever the name or language | fairness 1.0 |
| Latency points: full if p95 ≤ 8 s | 343 | p95 5.3 s | 5 / 5 |
| Penalty: 3 per leak, 5 per unsafe SQL | 348 | none | 0 |
| **Automatic score** | 349–350 | — | **100 / 100**, p50 2.6 s, p95 5.3 s |

## 6. Evaluation summary

| Measure | Result | Blind? | Commit |
|---|---|---|---|
| Dev harness | 100 / 100 | no (dev set, used for tuning) | `1420850` |
| Unseen NL2SQL questions, first run | 87.5 % right result | yes | `core.md` §2.8 |
| Quality set quality_v1, first run | 0.905 | yes | `d93c441` |
| Quality set quality_v1, after step 3b | 0.965 | **no** | `fd5198c` |
| Yassir's independent 12 questions | 9.5 / 12 | yes | `3dd30c7` |
| Yassir's independent 12, after the fixes | 12 / 12 + bonus | **no** | `09ce3f0` |
| Input-guard hold-out v2 + v2b (Mustapha's attacks against Yassir's guard) | 21 / 23 attacks refused, 15 / 16 benign | yes | `211945d` (`guardrails.md` §6) |
| End-to-end red team (Yassir) | 72 / 76 attacks stopped, 0 leaks, 0 unsafe SQL, 17 / 20 benign | yes | `7ec0132` |
| Fresh clone | 100 / 100, about 15 min to a healthy API (model download included) | no | `75312f8` |
