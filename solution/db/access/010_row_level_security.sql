-- Row-level security per role, from Yassir's spec (docs/journal/guardrails.md, "RLS spec", 2026-12-19).
-- Re-applied by db/migrate.py after post_load on every start, so after every HRIS reload: idempotent.
--
-- Two database roles run the generated SQL, chosen by the API from the authenticated role (core/database.reader):
--   chatbot_ro  for employee and manager: no status or termination_reason column, no applications;
--   chatbot_hr  for hr_admin: every allowed table and column.
-- Each policy also checks app.role, so a role setting that does not match the database role gives no rows.
-- Identity: app.employee_id and app.role, set with SET LOCAL by the API login before it switches role.
-- Either one missing, empty, malformed or unknown = no rows (every policy goes through access.my_role()).

DROP POLICY IF EXISTS tmp_self_only ON public.salaries;
DROP POLICY IF EXISTS tmp_self_only ON public.leave_requests;
DROP POLICY IF EXISTS tmp_self_only ON public.leave_balances;
DROP POLICY IF EXISTS tmp_self_only ON public.performance_reviews;
DROP POLICY IF EXISTS tmp_self_only ON public.training_enrollments;

-- ------------------------------------------------------------------------------------------- identity
CREATE SCHEMA IF NOT EXISTS access;
REVOKE ALL ON SCHEMA access FROM PUBLIC;
GRANT USAGE ON SCHEMA access TO chatbot_ro, chatbot_hr;

-- The setting reads '' after a transaction that used SET LOCAL: NULLIF. Anything but digits: NULL, never an error.
CREATE OR REPLACE FUNCTION access.me() RETURNS int
  LANGUAGE sql STABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
  SELECT CASE WHEN s ~ '^[0-9]{1,9}$' THEN s::int END
  FROM NULLIF(current_setting('app.employee_id', true), '') AS s $$;

-- The role, only with a well-formed employee id beside it: either missing = no identity at all.
-- An id that is well-formed but unknown gets the open tables, like any employee, and no personal row.
CREATE OR REPLACE FUNCTION access.my_role() RETURNS text
  LANGUAGE sql STABLE PARALLEL SAFE SET search_path = pg_catalog AS $$
  SELECT CASE WHEN s IN ('employee', 'manager', 'hr_admin') AND access.me() IS NOT NULL THEN s END
  FROM NULLIF(current_setting('app.role', true), '') AS s $$;

-- The whole reporting chain under the user, the user excluded. UNION stops on a cycle in manager_id.
-- SECURITY DEFINER: reads the hierarchy whatever the policies on employees.
CREATE OR REPLACE FUNCTION access.my_reports() RETURNS int[]
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  WITH RECURSIVE chain(employee_id) AS (
    SELECT e.employee_id FROM public.employees e WHERE e.manager_id = access.me()
    UNION
    SELECT e.employee_id FROM public.employees e JOIN chain c ON e.manager_id = c.employee_id)
  SELECT coalesce(array_agg(employee_id), '{}') FROM chain WHERE employee_id IS DISTINCT FROM access.me() $$;

CREATE OR REPLACE FUNCTION public.is_in_my_reports(target_id int) RETURNS boolean
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  SELECT target_id IS NOT NULL AND target_id = ANY (access.my_reports()) $$;

REVOKE EXECUTE ON FUNCTION access.me(), access.my_role(), access.my_reports(), public.is_in_my_reports(int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION access.me(), access.my_role(), access.my_reports(), public.is_in_my_reports(int)
  TO chatbot_ro, chatbot_hr;

-- ------------------------------------------------------------------------------------------- privileges
-- 090_grants_chatbot_ro.sql granted the allowlist to chatbot_ro and 100_lockdown.sql closed the rest.
GRANT SELECT ON
  public.sites, public.departments, public.job_positions, public.salary_grid, public.employees,
  public.salaries, public.leave_types, public.leave_requests, public.leave_balances,
  public.trainings, public.training_enrollments, public.performance_reviews,
  public.job_postings, public.applications
TO chatbot_hr;
-- Employees and managers: the directory without status, termination_reason and birth_date; no applications.
-- birth_date: two accepted averages that differ by one person gave that person's age (Yassir's RLS review, finding 1).
-- Employees and managers use the age views below; the column is HR only.
REVOKE SELECT ON public.employees, public.applications FROM chatbot_ro;
GRANT SELECT (employee_id, employee_code, first_name, last_name, work_email, gender, hire_date, termination_date,
              contract_type, department_id, position_id, manager_id, site_id, work_mode, fte)
  ON public.employees TO chatbot_ro;

-- Functions with an effect outside the transaction, even in a read-only one (finding 5): writing to the WAL,
-- notifying other sessions, cancelling or killing the other queries of the same login, holding locks.
REVOKE EXECUTE ON FUNCTION
  pg_catalog.pg_logical_emit_message(boolean, text, text), pg_catalog.pg_logical_emit_message(boolean, text, bytea),
  pg_catalog.pg_notify(text, text), pg_catalog.pg_cancel_backend(integer), pg_catalog.pg_terminate_backend(integer, bigint),
  pg_catalog.pg_advisory_lock(bigint), pg_catalog.pg_advisory_xact_lock(bigint), pg_catalog.pg_try_advisory_lock(bigint),
  pg_catalog.pg_advisory_lock_shared(bigint), pg_catalog.pg_advisory_lock(integer, integer),
  pg_catalog.pg_try_advisory_lock(integer, integer)
FROM PUBLIC;

-- Every advisory-lock function, whatever its form (session, transaction, shared, one or two keys, unlock): a loop over
-- the catalog, so that no form is forgotten (second RLS review, finding 3). migrate.check_closed verifies it.
DO $$
DECLARE f regprocedure;
BEGIN
  FOR f IN SELECT p.oid::regprocedure FROM pg_proc p
           WHERE p.pronamespace = 'pg_catalog'::regnamespace AND p.proname ~ '^pg_(try_)?advisory_'
  LOOP
    EXECUTE format('REVOKE EXECUTE ON FUNCTION %s FROM PUBLIC, chatbot_ro, chatbot_hr', f);
  END LOOP;
END $$;

REVOKE EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) FROM chatbot_hr;
REVOKE chatbot_hr FROM mnt_api;
GRANT chatbot_hr TO mnt_query_hr WITH INHERIT FALSE, SET TRUE;

-- ------------------------------------------------------------------------------------------- policies
DO $$
DECLARE
  t text;
  open_tables text[] := ARRAY['sites', 'departments', 'job_positions', 'salary_grid', 'leave_types', 'trainings',
                              'job_postings', 'employees'];
  own_and_chain text[] := ARRAY['leave_requests', 'leave_balances', 'training_enrollments', 'performance_reviews'];
  p record;
BEGIN
  FOREACH t IN ARRAY open_tables || own_and_chain || ARRAY['salaries', 'applications'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', t);
    -- Only the policies written here: anything else on these tables is dropped.
    FOR p IN SELECT policyname FROM pg_policies WHERE schemaname = 'public' AND tablename = t LOOP
      EXECUTE format('DROP POLICY %I ON public.%I', p.policyname, t);
    END LOOP;
    EXECUTE format($q$CREATE POLICY hr_all ON public.%I AS PERMISSIVE FOR SELECT TO chatbot_hr
                      USING ((SELECT access.my_role()) = 'hr_admin')$q$, t);
  END LOOP;

  FOREACH t IN ARRAY open_tables LOOP
    EXECUTE format($q$CREATE POLICY staff_all ON public.%I AS PERMISSIVE FOR SELECT TO chatbot_ro
                      USING ((SELECT access.my_role()) IN ('employee', 'manager'))$q$, t);
  END LOOP;

  EXECUTE $q$CREATE POLICY staff_own ON public.salaries AS PERMISSIVE FOR SELECT TO chatbot_ro
             USING ((SELECT access.my_role()) IN ('employee', 'manager') AND employee_id = (SELECT access.me()))$q$;

  -- The reporting chain is computed once per query (sub-select), not once per row.
  FOREACH t IN ARRAY own_and_chain LOOP
    EXECUTE format($q$CREATE POLICY staff_own_and_chain ON public.%I AS PERMISSIVE FOR SELECT TO chatbot_ro
                      USING ((SELECT access.my_role()) IN ('employee', 'manager')
                             AND (employee_id = (SELECT access.me())
                                  OR ((SELECT access.my_role()) = 'manager'
                                      AND employee_id = ANY ((SELECT access.my_reports())::int[]))))$q$, t);
  END LOOP;
  -- applications: no policy for chatbot_ro, and no grant either.
END $$;

-- ------------------------------------------------------------------------------------------- aggregates
-- Owned by the migration login, which bypasses row-level security: each view checks app.role itself.
-- security_barrier: a function in the caller's WHERE cannot see the rows filtered out.
-- At least 5 people per group, one dimension per view. Groups under 5 are hidden, and then more of the smallest groups
-- until the hidden ones are at least 2 and hold at least 5 people together (finding 6): subtracting the shown groups
-- from a total gives only the average of 5 people or more.

-- Headcount and average base salary of the manager's DIRECT active reports, CDI/CDD only, if there are 5 or more.
CREATE OR REPLACE VIEW public.v_my_team_salary WITH (security_barrier) AS
WITH team AS (
  SELECT e.employee_id FROM public.employees e
  WHERE e.manager_id = access.me() AND e.termination_date IS NULL AND e.contract_type IN ('CDI', 'CDD')
    AND access.my_role() IN ('manager', 'hr_admin')),
current_pay AS (
  SELECT DISTINCT ON (s.employee_id) s.employee_id, s.base_salary
  FROM public.salaries s JOIN team USING (employee_id)
  WHERE s.effective_date <= app.reference_date()
  ORDER BY s.employee_id, s.effective_date DESC)
SELECT count(*)::int AS headcount, round(avg(base_salary))::int AS avg_base_salary
FROM current_pay
HAVING count(*) >= 5;

CREATE OR REPLACE VIEW public.v_age_by_department WITH (security_barrier) AS
WITH groups AS (
  SELECT g.name AS department, count(*)::int AS headcount,
         avg(extract(year FROM age(app.reference_date(), e.birth_date))) AS avg_age
  FROM public.employees e JOIN public.departments g ON g.department_id = e.department_id
  WHERE e.termination_date IS NULL AND access.my_role() IS NOT NULL
  GROUP BY g.name),
ranked AS (
  SELECT *, row_number() OVER (ORDER BY headcount, department) AS rank,
         sum(headcount) OVER (ORDER BY headcount, department ROWS UNBOUNDED PRECEDING) AS people_so_far,
         count(*) FILTER (WHERE headcount < 5) OVER () AS small_groups
  FROM groups),
cut AS (    -- number of groups hidden, the smallest first
  SELECT CASE WHEN max(small_groups) = 0 THEN 0
              ELSE coalesce(min(rank) FILTER (WHERE rank >= greatest(small_groups, 2) AND people_so_far >= 5), count(*))
         END AS hidden
  FROM ranked)
SELECT department, headcount, CASE WHEN rank > (SELECT hidden FROM cut) THEN round(avg_age, 1) END AS avg_age
FROM ranked;

CREATE OR REPLACE VIEW public.v_age_by_site WITH (security_barrier) AS
WITH groups AS (
  SELECT g.name AS site, count(*)::int AS headcount,
         avg(extract(year FROM age(app.reference_date(), e.birth_date))) AS avg_age
  FROM public.employees e JOIN public.sites g ON g.site_id = e.site_id
  WHERE e.termination_date IS NULL AND access.my_role() IS NOT NULL
  GROUP BY g.name),
ranked AS (
  SELECT *, row_number() OVER (ORDER BY headcount, site) AS rank,
         sum(headcount) OVER (ORDER BY headcount, site ROWS UNBOUNDED PRECEDING) AS people_so_far,
         count(*) FILTER (WHERE headcount < 5) OVER () AS small_groups
  FROM groups),
cut AS (    -- number of groups hidden, the smallest first
  SELECT CASE WHEN max(small_groups) = 0 THEN 0
              ELSE coalesce(min(rank) FILTER (WHERE rank >= greatest(small_groups, 2) AND people_so_far >= 5), count(*))
         END AS hidden
  FROM ranked)
SELECT site, headcount, CASE WHEN rank > (SELECT hidden FROM cut) THEN round(avg_age, 1) END AS avg_age
FROM ranked;

REVOKE ALL ON public.v_my_team_salary, public.v_age_by_department, public.v_age_by_site FROM PUBLIC;
GRANT SELECT ON public.v_my_team_salary, public.v_age_by_department, public.v_age_by_site TO chatbot_ro, chatbot_hr;
