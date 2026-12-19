-- Last file of this folder. Re-applied after EVERY HRIS reload, because DROP ... CASCADE also drops
-- grants, views and policies.
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, mnt_api;      -- the API role never reads the HRIS
REVOKE ALL ON public.employee_private, public.app_config FROM chatbot_ro;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM chatbot_ro;
REVOKE ALL ON ALL TABLES IN SCHEMA app FROM PUBLIC, chatbot_ro;
-- Temporary tables could fill the disk.
DO $$ BEGIN EXECUTE format('REVOKE TEMPORARY ON DATABASE %I FROM PUBLIC', current_database()); END $$;
-- The monitoring dashboard reads the views of schema monitoring only (db/monitoring/).
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM mnt_dashboard;
REVOKE ALL ON ALL TABLES IN SCHEMA app FROM mnt_dashboard;
REVOKE ALL ON SCHEMA app FROM mnt_dashboard;
