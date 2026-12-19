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
-- Only the query logins may, before they switch to their chatbot role (core/database.reader).
REVOKE EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) FROM PUBLIC, chatbot_ro, mnt_api;
GRANT EXECUTE ON FUNCTION pg_catalog.set_config(text, text, boolean) TO mnt_query_staff, mnt_query_hr;
-- One login per chatbot role (Yassir's RLS review, finding 2): from chatbot_ro, SET ROLE chatbot_hr is refused because
-- mnt_query_staff is not a member of chatbot_hr. INHERIT FALSE: the login reads no HR table until it takes the role.
REVOKE chatbot_ro FROM mnt_api;
GRANT chatbot_ro TO mnt_query_staff WITH INHERIT FALSE, SET TRUE;
