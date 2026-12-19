-- Tables the generated SQL may read. An allowlist: a table that is not named here stays closed.
-- Never here: employee_private, app_config, anything in schema app.
GRANT USAGE ON SCHEMA public TO chatbot_ro;
GRANT SELECT ON
  public.sites, public.departments, public.job_positions, public.salary_grid, public.employees,
  public.salaries, public.leave_types, public.leave_requests, public.leave_balances,
  public.trainings, public.training_enrollments, public.performance_reviews,
  public.job_postings, public.applications
TO chatbot_ro;

-- Tables with personal rows: closed by default, one's own rows only, whatever the role.
-- Temporary: db/access/*.sql drops tmp_self_only and creates the policies per role.
-- NULLIF: after a transaction, a setting made with SET LOCAL reads as '' and not as NULL.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['salaries', 'leave_requests', 'leave_balances', 'performance_reviews',
                           'training_enrollments'] LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tmp_self_only ON public.%I', t);
    EXECUTE format($p$CREATE POLICY tmp_self_only ON public.%I FOR SELECT TO chatbot_ro
      USING (employee_id = NULLIF(current_setting('app.employee_id', true), '')::int)$p$, t);
  END LOOP;
END $$;

-- The identity lives in settings, so the generated SQL must not be able to change a setting.
-- Only the API login may, before it switches to chatbot_ro (nl2sql/execution.py).
REVOKE EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) FROM PUBLIC, chatbot_ro;
GRANT EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) TO mnt_api;
-- INHERIT FALSE: the API reads no HR table until it explicitly takes the chatbot_ro role.
GRANT chatbot_ro TO mnt_api WITH INHERIT FALSE, SET TRUE;
