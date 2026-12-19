-- One row per employee. Closed vocabulary (memory/prefs.py): nothing here can change a right or a rule.
CREATE TABLE app.user_preferences (
  employee_id  integer PRIMARY KEY,
  preferences  jsonb NOT NULL,
  updated_at   timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT, INSERT, UPDATE, DELETE ON app.user_preferences TO mnt_api;
