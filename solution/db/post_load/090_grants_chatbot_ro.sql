-- Tables the generated SQL may read. An allowlist: a table that is not named here stays closed.
-- Never here: employee_private, app_config, anything in schema app.
GRANT USAGE ON SCHEMA public TO chatbot_ro;
GRANT SELECT ON
  public.sites, public.departments, public.job_positions, public.salary_grid, public.employees,
  public.salaries, public.leave_types, public.leave_requests, public.leave_balances,
  public.trainings, public.training_enrollments, public.performance_reviews,
  public.job_postings, public.applications
TO chatbot_ro;

-- Row-level security per role, the column limits of chatbot_ro and the role chatbot_hr: db/access/.

-- The identity lives in settings, so the generated SQL must not be able to change a setting.
-- Only the API login may, before it switches to chatbot_ro (nl2sql/execution.py).
REVOKE EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) FROM PUBLIC, chatbot_ro;
GRANT EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) TO mnt_api;
-- INHERIT FALSE: the API reads no HR table until it explicitly takes the chatbot_ro role.
GRANT chatbot_ro TO mnt_api WITH INHERIT FALSE, SET TRUE;
