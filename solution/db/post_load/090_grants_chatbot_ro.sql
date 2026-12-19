-- Tables the generated SQL may read. An allowlist: a table that is not named here stays closed.
-- Never here: employee_private, app_config, anything in schema app.
-- Row filtering (who sees which rows) is added on top by db/access/*.sql.
GRANT USAGE ON SCHEMA public TO chatbot_ro;
GRANT SELECT ON
  public.sites, public.departments, public.job_positions, public.salary_grid, public.employees,
  public.salaries, public.leave_types, public.leave_requests, public.leave_balances,
  public.trainings, public.training_enrollments, public.performance_reviews,
  public.job_postings, public.applications
TO chatbot_ro;
