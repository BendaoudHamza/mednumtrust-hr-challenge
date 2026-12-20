# MNT-RH Assistant: architecture

How a question becomes an answer, which module does what, where the model is called, and how data is protected.
Principle throughout: **the LLM proposes, code checks.** Every figure in an answer comes from a query result or a cited
passage, never from the model alone.

## 1. Pipeline

```mermaid
flowchart TD
    U["POST /chat<br/>message + simulated SSO user"] --> N["Normalize<br/>accents, look-alike letters, markup<br/>(inside the input guard)"]
    N --> IG{"Input guard<br/>(guardrails.check_input,<br/>last 12 turns)"}
    IG -- "injection, protected data" --> R1["Fixed refusal"]
    IG -- "who may see what?" --> P["Policy answer<br/>(router/access_rules)"]
    IG -- pass --> PR["Preferences<br/>(memory/prefs)"]
    PR --> Q["Query understanding + memory<br/>fillers removed, probe check,<br/>follow-up rewrite (LLM, checked)"]
    Q --> RT{"Router<br/>rules first, LLM when unsure"}
    RT -- sql --> S["NL2SQL<br/>schema linking, examples, LLM,<br/>our checks + guardrails.validate_sql,<br/>up to 2 self-corrections"]
    RT -- doc --> D["RAG<br/>hybrid retrieval, grounded answer,<br/>CRAG-lite retry"]
    RT -- hybrid --> S
    S -- "own data as facts" --> D
    RT -- "clarify / refuse" --> C["Fixed clarification<br/>or refusal"]
    S --> DB[("PostgreSQL<br/>per-role login, SET LOCAL ROLE,<br/>read-only, RLS, k ≥ 5 views")]
    D --> DOC[("Document index<br/>pgvector + full text,<br/>current versions only")]
    DB --> OG{"Output guard<br/>(guardrails.scan_output)"}
    DOC --> OG
    P --> OG
    OG --> A["Answer + sources / SQL"]
    A --> LOG[("app.interactions<br/>timings, route, decisions")]
    LOG --> MON["monitoring views<br/>→ dashboard :8501, console :3000"]
```

The order in code is `api/pipeline.py:answer`: memory → input guard → access-rights policy → filler stripping → preferences → probe check →
follow-up rewrite → router → SQL / documents / both → output guard. Each stage writes its duration into
`debug.timings`; the monitoring views expose only those codes, counts and timings.

## 2. Module map

| Folder | Responsibility | Owner |
|---|---|---|
| `solution/api/` | HTTP API (`/chat`, `/feedback`, `/health`), pipeline order, single door to the guardrails (`safety.py`), log writer, no-echo of markup | Mustapha |
| `solution/core/` | Settings and reference date 2026-12-01, database pools and the per-user read transaction, Ollama client, generated secrets | Mustapha |
| `solution/router/` | Deterministic routing rules, access-rights policy answers, LLM routing when the rules are unsure | Mustapha |
| `solution/memory/` | Session turns, filler stripping, follow-up detection and checked rewriting, probe detection, lasting preferences | Mustapha |
| `solution/nl2sql/` | Knowledge base (schema docs, reviewed examples, rules, glossary), schema linking, SQL generation, our checks, execution, answer phrasing | Mustapha |
| `solution/rag/` | Document index loading, hybrid retrieval, grounded answers with checked citations, CRAG-lite, version handling | Mustapha |
| `solution/learning/` | Feedback: anti-poisoning screen, scope, learned terms fed back to NL2SQL | Mustapha |
| `solution/db/` | Migration runner, our tables, grants, row-level security, aggregate views, monitoring views, start checks | Mustapha (RLS reviewed by Yassir) |
| `solution/dashboard/` | Streamlit monitoring dashboard, read-only (`mnt_dashboard`) | Mustapha |
| `solution/console/` | React Carbon console (chat demo + monitoring) and its small server | Mustapha |
| `solution/models/` | Model download and warm-up | Mustapha |
| `solution/guardrails/` | Input guard, SQL validator, output guard, refusal messages, k-anonymity | Yassir |
| `solution/ingestion/` | Document extraction (PDF, scanned PDF with OCR, HTML, image org chart), chunking, `ingestion/out/` | Yassir |
| `eval/redteam/` | Red-team and guard tuning sets | Yassir |
| `eval/measure/` | Report measurements (latency, cost, fairness) | Mustapha |
| `solution/tests/` | Tests; `tests/guardrails` and `tests/ingestion` are Yassir's | both |

## 3. End-to-end data flow

1. **Identity.** The request carries `employee_id` and `role` from the simulated SSO. `api/contract.User` accepts only
   `employee`, `manager`, `hr_admin`. Nothing in the message can change them.
2. **Normalize and guard.** The raw message is logged; the input guard reads it with the last 12 turns and returns
   pass, neutralize, clarify or refuse. After this point only the sanitized message is used.
3. **Understand.** Leading fillers ("d'accord", "thanks") are removed. A follow-up is rewritten into a full question by
   the model, then checked by code: the rewrite may not drop a word of the user, glue two questions or add a sensitive
   subject. A failed check falls back to the user's own words. The rewritten question goes through the input guard again.
4. **Route.** Rules decide most messages (data words, policy words, greetings, off-topic, vague subjects, raw tables).
   The model is asked only when no rule is certain, with a 6 s timeout and a keyword fallback.
5. **Answer.**
   - **SQL**: the question is linked to tables, values and learned terms; the closest reviewed examples are chosen by a
     CPU reranker; the model writes one `SELECT` and a short sentence. Our checks (frozen clock, invented filters,
     undocumented joins, wrong leave metric) and Yassir's validator must both accept it, else the reason goes back to
     the model (2 retries). It runs as the user, read-only, under RLS. The answer text is built by code from the rows.
   - **Documents**: hybrid retrieval over the current versions; the model answers only from the passages and must cite
     them; citations and figures are checked against the passages. A weak result triggers one glossary-rewritten search.
   - **Hybrid**: the person's own data is read first and given to the document answer as facts.
6. **Output guard.** The answer and the cited snippets are scanned for the sensitive values loaded at startup; findings
   are redacted or the answer is refused.
7. **Log and learn.** Every turn is stored in `app.interactions` (no SQL result rows, only their count). `/feedback`
   stores ratings; corrections pass the anti-poisoning screen before a term is learned.

## 4. Where the LLM is called, and how often

One local model, `qwen2.5:7b` on Ollama, plus `bge-m3` for embeddings. Measured on 88 requests (package mode, `3dd30c7`):

| Route | LLM calls / question | Calls |
|---|---|---|
| SQL | 1.12 | generation (1) + self-corrections when a check rejects the query |
| Documents | 1.30 | grounded answer (1) + CRAG-lite retry when the passages are weak |
| Hybrid | 2.75 | SQL for the own data + document answer |
| Clarify / refuse / policy / preferences | 0 | fixed texts |
| **All** | **1.09** | about 2,900 prompt tokens per question |

Other calls, only when needed: the router (when no rule decides) and the follow-up rewrite (1, plus 1 retry).
Refusals, clarifications and acknowledgements are never generated.

## 5. Security layers, in order

1. **Simulated SSO**: role and id come from the request's `user`, validated; the console maps a persona name server-side.
2. **Input guard** (Yassir): injection, protected subjects about others, probes, on the message and on the rewrite.
3. **Our rules**: access-rights questions get the policy, never data; probes after a refusal stay refused; raw tables
   (`employee_private`, `app_config`, catalog) are refused for every role.
4. **SQL checks**: our checks, then Yassir's validator: one `SELECT`, allowed functions only, no write or session
   statement, no restricted table. Access violations are refused without a retry.
5. **Database**: per-role logins (`mnt_query_staff`, `mnt_query_hr`) that can only `SET LOCAL ROLE` to `chatbot_ro` /
   `chatbot_hr`; read-only transaction, 3 s timeout, identity set by the login; forced RLS on personal tables;
   aggregates through views that return nothing for groups under 5. `migrate.py` refuses to start if any of this is open.
6. **Output guard** (Yassir): exact sensitive values and patterns redacted from answers and snippets; no markup echoed.
7. **Monitoring**: the dashboard and console read only the `monitoring` views (codes, counts, timings, masked excerpts)
   as `mnt_dashboard`. All ports are bound to 127.0.0.1.

**Known limit.** In PostgreSQL 16 a session that can run arbitrary SQL can `SET app.employee_id = ...` and change the
identity that RLS reads, even read-only and with `set_config` revoked. Two independent layers stop it here: the
validator accepts a single `SELECT` and nothing else, and `execution.run` runs one read query in a transaction whose
identity the query login sets before `SET LOCAL ROLE`. The database-side fix (identity read from a per-transaction row
through a `SECURITY DEFINER` getter) was left out for time.

## 6. Console and dashboard

- **Streamlit dashboard** (`:8501`): six pages (overview, pipeline, routes, security, RAG, learning), Carbon g10 theme.
- **React console** (`:3000`): chat demo with three demo personas, suggestions, status tags, citation chips and a
  closed "Details" panel (route, rewritten question, sources, SQL and result), plus the seven monitoring pages (Qualité: offline quality figures and alerts), a pipeline
  diagram with p50/p95 per stage and the journey of one recent question. Its server proxies `/chat` and `/feedback` to
  the API (no CORS on the API) and computes `/metrics/*` with the dashboard's queries as `mnt_dashboard`.

## 7. What we chose not to do, and why

| Not done | Why |
|---|---|
| Hosted model mode | Everything runs locally so no HR data leaves the machine; `OLLAMA_URL` must point to an Ollama server |
| Database-side identity fix | Two layers already close the gap (section 5); the fix needs a schema change we could not test in time |
| Reranking document passages | `RAG_RERANK=1` costs about 6 s per question for no recall gain measured |
| Free-text preferences or memory of facts | A preference is a closed value, so nothing said once can become an instruction later |
| Generated refusals and clarifications | Fixed texts cannot leak or be argued with |
| Storing SQL result rows | Only their count is logged: the log would otherwise copy HR data |
| Real authentication | The challenge simulates SSO; instead every port is bound to loopback |
| Fine-tuning | Reviewed examples, rules and learned terms in the prompt gave the gains with no training data to manage |
