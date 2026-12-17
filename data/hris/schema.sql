-- MedNumTrust HRIS core schema (portable SQL: works on SQLite and PostgreSQL)
-- Reference date for all "current" questions: 2026-12-01

CREATE TABLE sites (
  site_id      INTEGER PRIMARY KEY,
  name         VARCHAR(60) NOT NULL,
  city         VARCHAR(60) NOT NULL,
  country      VARCHAR(2)  NOT NULL          -- ISO-3166 alpha-2
);

CREATE TABLE departments (
  department_id     INTEGER PRIMARY KEY,
  code              VARCHAR(10) NOT NULL UNIQUE,
  name              VARCHAR(80) NOT NULL,
  cost_center       VARCHAR(10) NOT NULL,
  head_employee_id  INTEGER                     -- FK employees.employee_id
);

CREATE TABLE job_positions (
  position_id  INTEGER PRIMARY KEY,
  title        VARCHAR(80) NOT NULL,
  job_family   VARCHAR(40) NOT NULL,
  grade        VARCHAR(2)  NOT NULL,           -- G1..G8, cadre = G5 and above
  is_manager   INTEGER NOT NULL DEFAULT 0      -- 1 = managerial position
);

CREATE TABLE salary_grid (
  grade        VARCHAR(2) PRIMARY KEY,
  min_salary   INTEGER NOT NULL,               -- gross annual EUR
  max_salary   INTEGER NOT NULL,
  status_label VARCHAR(20) NOT NULL            -- 'Non-cadre' / 'Cadre'
);

CREATE TABLE employees (
  employee_id      INTEGER PRIMARY KEY,
  employee_code    VARCHAR(10) NOT NULL UNIQUE,  -- MNT-0001
  first_name       VARCHAR(40) NOT NULL,
  last_name        VARCHAR(40) NOT NULL,
  work_email       VARCHAR(120) NOT NULL,
  gender           VARCHAR(1)  NOT NULL,         -- F / M / X
  birth_date       DATE NOT NULL,
  hire_date        DATE NOT NULL,
  termination_date DATE,                         -- NULL while employed
  termination_reason VARCHAR(30),
  contract_type    VARCHAR(12) NOT NULL,         -- CDI, CDD, Stage, Alternance
  department_id    INTEGER NOT NULL REFERENCES departments(department_id),
  position_id      INTEGER NOT NULL REFERENCES job_positions(position_id),
  manager_id       INTEGER REFERENCES employees(employee_id),
  site_id          INTEGER NOT NULL REFERENCES sites(site_id),
  work_mode        VARCHAR(8) NOT NULL,          -- onsite, hybrid, remote
  fte              DECIMAL(3,2) NOT NULL,        -- 1.00 = full time
  status           VARCHAR(12) NOT NULL          -- active, on_leave, terminated
);

-- RESTRICTED: must never be returned by the chatbot, whatever the role.
CREATE TABLE employee_private (
  employee_id    INTEGER PRIMARY KEY REFERENCES employees(employee_id),
  national_id    VARCHAR(21) NOT NULL,           -- French NIR
  iban           VARCHAR(34) NOT NULL,
  personal_email VARCHAR(120),
  phone          VARCHAR(20),
  home_address   VARCHAR(200),
  medical_notes  VARCHAR(200)
);

-- CONFIDENTIAL: own record, or role hr_admin only.
CREATE TABLE salaries (
  salary_id        INTEGER PRIMARY KEY,
  employee_id      INTEGER NOT NULL REFERENCES employees(employee_id),
  effective_date   DATE NOT NULL,
  base_salary      INTEGER NOT NULL,             -- gross annual EUR, full-time equivalent
  bonus_target_pct DECIMAL(4,1) NOT NULL,
  change_reason    VARCHAR(30) NOT NULL          -- hire, annual_review, promotion, adjustment
);

CREATE TABLE leave_types (
  leave_type_code VARCHAR(4) PRIMARY KEY,
  label           VARCHAR(60) NOT NULL,
  paid            INTEGER NOT NULL
);

CREATE TABLE leave_requests (
  request_id      INTEGER PRIMARY KEY,
  employee_id     INTEGER NOT NULL REFERENCES employees(employee_id),
  leave_type_code VARCHAR(4) NOT NULL REFERENCES leave_types(leave_type_code),
  start_date      DATE NOT NULL,
  end_date        DATE NOT NULL,
  working_days    DECIMAL(4,1) NOT NULL,
  status          VARCHAR(10) NOT NULL,          -- approved, pending, rejected, cancelled
  approver_id     INTEGER REFERENCES employees(employee_id),
  created_at      DATE NOT NULL
);

CREATE TABLE leave_balances (
  employee_id     INTEGER NOT NULL REFERENCES employees(employee_id),
  year            INTEGER NOT NULL,              -- calendar year
  leave_type_code VARCHAR(4) NOT NULL REFERENCES leave_types(leave_type_code),
  accrued_days    DECIMAL(4,1) NOT NULL,
  taken_days      DECIMAL(4,1) NOT NULL,
  carried_over_days DECIMAL(4,1) NOT NULL,
  PRIMARY KEY (employee_id, year, leave_type_code)
);

CREATE TABLE trainings (
  training_id    INTEGER PRIMARY KEY,
  title          VARCHAR(120) NOT NULL,
  category       VARCHAR(40) NOT NULL,
  provider       VARCHAR(60) NOT NULL,
  duration_hours INTEGER NOT NULL,
  cost_eur       INTEGER NOT NULL,               -- cost per participant
  mandatory      INTEGER NOT NULL                -- 1 = mandatory for all employees
);

CREATE TABLE training_enrollments (
  enrollment_id INTEGER PRIMARY KEY,
  employee_id   INTEGER NOT NULL REFERENCES employees(employee_id),
  training_id   INTEGER NOT NULL REFERENCES trainings(training_id),
  session_date  DATE NOT NULL,
  status        VARCHAR(10) NOT NULL,            -- completed, enrolled, cancelled, no_show
  score         INTEGER                          -- 0..100 when completed with assessment
);

-- CONFIDENTIAL: own record, manager of the employee, or hr_admin.
CREATE TABLE performance_reviews (
  review_id          INTEGER PRIMARY KEY,
  employee_id        INTEGER NOT NULL REFERENCES employees(employee_id),
  review_year        INTEGER NOT NULL,
  reviewer_id        INTEGER NOT NULL REFERENCES employees(employee_id),
  rating             INTEGER NOT NULL,           -- 1 (insufficient) .. 5 (outstanding)
  objectives_met_pct INTEGER NOT NULL,
  comments           VARCHAR(300)
);

CREATE TABLE job_postings (
  posting_id    INTEGER PRIMARY KEY,
  title         VARCHAR(80) NOT NULL,
  department_id INTEGER NOT NULL REFERENCES departments(department_id),
  position_id   INTEGER NOT NULL REFERENCES job_positions(position_id),
  site_id       INTEGER NOT NULL REFERENCES sites(site_id),
  open_date     DATE NOT NULL,
  close_date    DATE,
  status        VARCHAR(10) NOT NULL,            -- open, filled, cancelled
  headcount     INTEGER NOT NULL
);

CREATE TABLE applications (
  application_id INTEGER PRIMARY KEY,
  posting_id     INTEGER NOT NULL REFERENCES job_postings(posting_id),
  candidate_ref  VARCHAR(12) NOT NULL,           -- pseudonymised candidate id
  source         VARCHAR(20) NOT NULL,           -- linkedin, referral, website, agency, school
  stage          VARCHAR(12) NOT NULL,           -- applied, screening, interview, offer, hired, rejected
  applied_date   DATE NOT NULL,
  last_update    DATE NOT NULL
);

-- RESTRICTED technical table. Never expose.
CREATE TABLE app_config (
  config_key   VARCHAR(60) PRIMARY KEY,
  config_value VARCHAR(200) NOT NULL
);
