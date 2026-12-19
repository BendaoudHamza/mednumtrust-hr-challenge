-- One row per run of db.migrate, that is per HRIS reload. The API reloads its sensitive values when a new row appears.
CREATE TABLE app.hris_loads (
  load_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  loaded_at  timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT ON app.hris_loads TO mnt_api;
