-- mnt_guard_loader reads the values that must never leave (employee_private, app_config), once at API startup,
-- so that scan_output can find them in an answer. Nothing else: no row of the HRIS, no table of schema app, no writing.
-- Re-applied after every HRIS reload, which drops the tables and their grants. migrate.check_closed verifies the result.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM mnt_guard_loader;
REVOKE ALL ON ALL TABLES IN SCHEMA app FROM mnt_guard_loader;
REVOKE ALL ON SCHEMA app FROM mnt_guard_loader;
GRANT USAGE ON SCHEMA public TO mnt_guard_loader;
GRANT SELECT (national_id, iban, personal_email, phone, home_address, medical_notes) ON public.employee_private TO mnt_guard_loader;
GRANT SELECT (config_value) ON public.app_config TO mnt_guard_loader;
