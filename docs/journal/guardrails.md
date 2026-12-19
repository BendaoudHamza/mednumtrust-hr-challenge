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

## Requests to teammate

Ordered by priority. None of these files is ours to edit.

1. **No `SELECT` on `salaries`, `leave_requests`, `leave_balances`, `performance_reviews` or `training_enrollments` before row-level security is in place** (step 4). On `employees`, grant columns rather than the table: `birth_date`, `gender`, `termination_reason` and `status` are not directory fields.
2. **`post_load`:** `REVOKE EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) FROM PUBLIC;`
3. **API, generated SQL:** one transaction per question. `BEGIN READ ONLY`, then `SET LOCAL` for `statement_timeout`, `app.employee_id` and `app.role`, with values taken from `user` only. Then run the validated query with `prepare=True`, and roll back. Use a connection pool separate from `mnt_api`.
4. **`migrate.py`:** apply `db/access/*.sql` on every start, in the same transaction as `post_load`.
5. **`migrate.py`, final check:** also abort if an application role has a write privilege on an HRIS table, if a granted confidential table has no row-level security, or if a view or `SECURITY DEFINER` function reachable by the roles reads a restricted table.
6. **API image:** the guardrails will live in `solution/guardrails/` (imported as `guardrails`), with their own `solution/guardrails/requirements.txt` (`sqlglot==30.41.0`). Once step 2a is pushed, `api/Dockerfile` needs `COPY guardrails guardrails` and a `pip install -r guardrails/requirements.txt`. At `3d94cc8` it copies neither.
7. **Optional:** `REVOKE TEMPORARY ON DATABASE mednumtrust FROM PUBLIC`.
