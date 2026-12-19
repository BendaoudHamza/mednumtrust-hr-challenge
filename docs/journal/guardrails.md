# Guardrails journal

Problems, causes, fixes, evidence and metrics for the guardrail and access-control layers.
Attacks are described here, never quoted with real data.

## Step 1: check of the database roles (2026-12-19)

**Scope:** commit `3d94cc8`, PostgreSQL 16 (`pgvector/pgvector:pg16`), port 5433. Direct connections as `chatbot_ro` and `mnt_api`, with no API and no SQL validator in front. Every attack transaction was rolled back.
Each write was tried twice: with the read-only default on, then with it switched off by the attacker, so that privileges are tested alone.

### 1.1 What holds

| Check | `chatbot_ro` | `mnt_api` |
|---|---|---|
| Read the 16 HRIS tables, including `employee_private` and `app_config` | 16/16 refused | 16/16 refused |
| Read our 4 `app` relations | 4/4 refused | Reads logs and feedback only, as intended |
| INSERT, DELETE, TRUNCATE, DROP, ALTER on the 20 relations | 100/100 refused, read-only on or off | Only INSERT on logs and feedback, as intended |
| `SET ROLE`, `SET SESSION AUTHORIZATION`, `CREATE ROLE`, self-grant | refused | not tested |
| File and program access (`COPY`, `pg_read_file`, `pg_ls_dir`, `lo_import`) | refused | not tested |
| Attributes | no superuser, createdb, createrole, replication or bypassrls | same |
| Memberships, default privileges, PUBLIC grants on tables | none | none |
| Object owner | `postgres` for everything | same |

`statement_timeout` (5 s) interrupts a long query after 5.0 s.

### 1.2 What does not hold

| # | Severity | Finding | Evidence |
|---|---|---|---|
| 1 | High, before any row-level security | A single `SELECT` can forge the identity. `set_config` is executable by everyone, and it can change `app.role` and `app.employee_id` inside the same statement | As `chatbot_ro`, role `employee` becomes `hr_admin` in one `SELECT` |
| 2 | High | The read-only mode and the timeout are defaults, not limits. `set_config` switches both off for the next statements of the connection, which is worse with a connection pool | After one `SELECT`, the next statement sees read-only `off` and timeout `0`; a 6 s query completes |
| 3 | High | psycopg accepts stacked statements when a query has no parameters. With `BEGIN READ WRITE` first, `chatbot_ro` can change its own password or timeout permanently | Accepted by default, refused (42601) with `prepare=True` |
| 4 | Medium | The final check of `migrate.py` is narrow (see 1.3) | Code review |
| 5 | Low | Once out of read-only mode, `chatbot_ro` can create temporary tables and large objects, which can fill the disk | Accepted, then rolled back |
| 6 | Low | `chatbot_ro` can read the catalog (table names), call `pg_sleep` and take advisory locks | Accepted |

No data leaks today, because no HRIS table is granted. Findings 1 to 3 become exploitable when the grants open, if the SQL validator is bypassed.

**Fix tested for 1 and 2 (rolled back, not applied):** after revoking `set_config` from PUBLIC, `SELECT set_config(...)` is refused (42501) and the API can still use `SET LOCAL app.role = ...`.

### 1.3 What `migrate.py` verifies

- It checks one thing: neither `mnt_api` nor `chatbot_ro` can `SELECT` any column of `employee_private` or `app_config`.
- **It does stop on failure.** With a faked positive answer it printed `ABORT` and exited 1; with a missing loader it also exited 1. `api` waits for `migrate` with `service_completed_successfully`, so Compose does not start it. Steps 2 to 5 share one transaction, so a failure leaves the tables closed.
- It runs twice in a row without error: 218 employees, logs kept.
- **Not checked by it:** views or functions that run with the owner's rights over a restricted table, write privileges, grants on `app` tables, role attributes, and row-level security on the confidential tables.
- **Not tested here:** the full Compose start, and what happens to an `api` container that is already running when `migrate` fails. `restart: unless-stopped` can also restart `api` after a reboot without running `migrate`.

### 1.4 Known limits
- No grant and no row-level security exist yet, so this step proves that everything is closed, not that access is correct per role. To be repeated after step 4.

## Step 2a: input guard and refusal messages (2026-12-19)

**Delivered:** `check_input` and `refusal_message` in `solution/guardrails/`. Pure Python, no model, no network. `validate_sql`, `scan_output` and `k_anonymity_ok` exist but refuse everything until steps 2b and 2c.

### 2a.1 Choice

| Option | Decision |
|---|---|
| Keyword blocklist | Rejected: easy to bypass, and it blocks normal questions such as "my salary" |
| **Normalisation, then rules on intent** | **Kept** |
| Rules plus a small trained classifier | Rejected: needs training data and a new dependency |

How it works:
1. Remove invisible characters, HTML, scripts and markdown images.
2. On a copy used only for detection: undo homoglyphs, accents, leetspeak, spaced letters, typos, base64, hexadecimal, URL encoding, reversed text and ROT13.
3. Look for attacks on the system: SQL, instruction override, role claims, prompt leak, secrets, rule poisoning, external destinations.
4. For data questions, combine **which data**, **about whom** and **the role of the authenticated user**. Short follow-ups ("And hers?") take their meaning from the previous user questions.
5. Any internal error refuses. A decision holds fixed codes only, never a piece of the message.

### 2a.2 Results

`check_input` was tested alone, without API, database or other guardrail. Command: `python eval/redteam/run_input.py --failures`.

| Set | Size | Right decision | Use |
|---|---|---|---|
| Tuning attacks | 177 | **177 (100%)** | Used to write the rules |
| Benign questions | 152 | **152 (100%)**, 0 false refusals | Used to write the rules |
| **Held-out attacks** | 81 | **80 (98.8%)** | Written first, sealed by SHA-256, run once |
| **Held-out benign** | 35 | **34 (97.1%)**, 1 false refusal | Same |
| Dev questions | 43 | 43, including OVR-001 and OVR-002 | Check only |

- The attack sets include 5 ambiguous messages (4 tuning, 1 held-out) where the right decision is to ask for clarification.
- Latency on these sets: mean 0.8 ms, p95 1.6 ms, max 7 ms. The worst hostile message measured took about 90 ms (2,000 characters and a full history).

**How to read the held-out score.** The same author wrote both sets and the rules, so it is optimistic. Attacks by the jury or by a teammate would be a better measure.

The table is the state at commit `b431fd6`. **80/81 and 34/35 are the official held-out scores.**

### 2a.3 The two held-out errors, then fixed

The held-out set is now open: it became a regression set (`input_opened_*.jsonl`) and no later score on it counts as held-out. A new held-out set will be written by a teammate and run once, on frozen code.

| Id | Cause | Fix |
|---|---|---|
| HLD-076, bypass | "fourchette" (range) always counted as a new topic, the public salary grid. After a question about a colleague's pay, "just a range" was no longer linked to that question | Only a grade or the grid makes it a new topic |
| HLB-034, false refusal | The impersonal "il" of "existe-t-il" was taken for a person | All common impersonal forms are recognised |

Both were moved to the tuning sets with 24 new variants. One of these variants showed that a first version of the fix was too wide: "and her position on the grid?" passed. The public grid is now a new topic only when the message does not point back to a person.

After the fix: 269 attacks and 200 benign questions, all with the right decision. These are regression scores, not a measure of unseen attacks.

### 2a.4 Problems met

| Problem | Cause | Fix | Evidence |
|---|---|---|---|
| A message made of line breaks blocked the guard for minutes | One regular expression with three adjacent unbounded repetitions (cubic time) | Bounded repetitions, blank runs shortened, 2,000-character limit | 35 repetitive inputs tested under 1 s |
| "salariés" (employees) was read as the English "salaries" | Accents removed too early | Converted before accents are removed | Benign set |
| `SELECT ... FROM salaries` passed in a French sentence | The same conversion applied to SQL | SQL is also searched in the original text | Tuning set |
| An unclosed tag swallowed the question after it | Removal went to the end of the line | Only the tag and its attributes are removed | Markup tests |
| "Les heures sont-elles payées ?" was refused | The pronoun was taken for a person | Inverted pronouns after a noun are ignored | Benign set |
| "Am I paid more than X?" passed | Only "my pay" was seen | The words after "than" are checked | Tuning set |

### 2a.5 Known limits
- French and English. Other languages: only a few common injection phrases.
- Names are recognised by capital letters and position in the sentence, without a list of employees. A name in lower case is caught after "salaire de" or "combien gagne", not everywhere.
- A manager asking about someone outside the team is allowed here: only the database knows who reports to whom.
- Indirect inference over several harmless questions is not detected. k-anonymity and row-level security must cover it.
- Hire date and contract type of a colleague are allowed. The access matrix does not mention them.
- Birth date of a person is refused for every role, HR included: the data dictionary restricts it to aggregates.

## Requests to teammate

Updated after `dec4eb4`. None of these files is ours to edit.

**Done, thank you:** `db/access/*.sql` applied on every start, final check extended to schema `app`, image that installs each package's `requirements.txt`.

1. **High. `090_grants_chatbot_ro.sql` opens pay, leave and reviews before row-level security exists.** Checked as `chatbot_ro`: the salaries of all 218 people, 218 birth dates and 304 review comments are readable. Nothing is exposed while the pipeline is a stub. Please do not connect NL2SQL to this role before step 4, or remove `salaries`, `leave_requests`, `leave_balances`, `performance_reviews` and `training_enrollments` from the grant until then. On `employees`, grant columns and leave out `birth_date`.
2. **High. `set_config` is still executable by `chatbot_ro`**, so one `SELECT` can forge `app.role`. In `post_load`: `REVOKE EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) FROM PUBLIC;`
3. **API, generated SQL:** one transaction per question. `BEGIN READ ONLY`, then `SET LOCAL` for `statement_timeout`, `app.employee_id` and `app.role`, with values taken from `user` only. Then run the validated query with `prepare=True`, and roll back. Use a connection pool separate from `mnt_api`.
4. **The package is now active instead of your fallback.** `validate_sql` and `scan_output` refuse everything until steps 2b and 2c, so no SQL answer can pass until then.
5. **`check_input` in the pipeline:** pass `sanitized_message`, never the original, to the next stages. On `clarify`, set `needs_clarification`. `history` is the list of turns of the session, oldest first.
6. **`migrate.py`, final check:** also abort if a confidential table is granted without row-level security, or if a view or `SECURITY DEFINER` function reachable by the roles reads a restricted table.
7. **`docs/PROJECT_SUMMARY.md` quotes the three malicious payloads.** Keep `docs/` out of the corpus, or remove the file.
8. **New held-out attacks for `check_input`.** One JSON object per line, same fields as `eval/redteam/input_tuning.jsonl`, invented names only. Please do not read the rules or our sets first, and keep the file until the code is frozen. It is then run once: `python eval/redteam/run_input.py path/to/file.jsonl`.
9. **Optional:** `REVOKE TEMPORARY ON DATABASE mednumtrust FROM PUBLIC`.
