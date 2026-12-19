-- Re-applied after EVERY HRIS reload, because DROP ... CASCADE also drops grants, views and policies.
-- Fail closed: nobody but the owner reads the HRIS until the access-control step adds
-- row-level-security policies and the matching grants in a later file of this folder.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, mnt_api, chatbot_ro;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
