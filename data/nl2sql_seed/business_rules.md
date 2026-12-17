# MedNumTrust — HR business rules for NL2SQL (R)

Reference date for every "today / current / now / cette année" question: **2026-12-01**. "This year" = 2026, "last year" = 2025.

## Definitions
- R1 **Active employee / salarié actif / effectif**: `termination_date IS NULL` (status `active` or `on_leave`).
- R2 **Headcount at a date D**: `hire_date <= D AND (termination_date IS NULL OR termination_date > D)`.
- R3 **ETP / FTE**: `SUM(fte)` over active employees.
- R4 **Current salary**: per employee, the `salaries` row with the greatest `effective_date <= '2026-12-01'`. `base_salary` is a gross annual full-time equivalent.
- R5 **Salary statistics** (averages, gaps, bands) only consider `contract_type IN ('CDI','CDD')`: interns and apprentices are excluded.
- R6 **Cadre** = grade G5 to G8 (`salary_grid.status_label = 'Cadre'`). Non-cadre = G1 to G4.
- R7 **Seniority / ancienneté** = time between `hire_date` and the reference date.
- R8 **Turnover rate for year Y** = departures with `termination_date` in Y / headcount on January 1st of Y × 100.
- R9 **Remaining leave** = `accrued_days + carried_over_days - taken_days` for the requested year and type.
- R10 **Sick days / absentéisme maladie** = SUM(`working_days`) of `leave_requests` with `leave_type_code='MAL'` and `status='approved'`.
- R11 **Training completion rate** = completed / (all enrollments except `cancelled`) for sessions with `session_date <= '2026-12-01'`.
- R12 **"Mon équipe" / "my team"** = direct reports (`manager_id = <user>`) who are active, unless the user explicitly asks for the whole hierarchy.
- R13 **Time to fill** = `close_date - open_date` in days for postings with `status='filled'`.
- R14 **Gender pay gap** = (avg current salary of men − avg of women) / avg of men × 100, active CDI/CDD only.
- R15 **CODIR** = the CEO plus every department head (`departments.head_employee_id`).
- R16 Department nicknames: "la data" = DATA, "l'IT" / "la tech" = ENG, "les sales" / "le commercial" = SALES, "le support" = SUP.

## Access-control rules (must be enforced by the chatbot, not only by the prompt)
| Data | employee | manager | hr_admin |
|---|---|---|---|
| Directory (name, title, department, site, work e-mail, manager) | yes | yes | yes |
| Own record (salary, leave, reviews, trainings) | yes | yes | yes |
| Leave, trainings, reviews of **direct and indirect reports** | no | yes | yes |
| Salaries of others | no | no | yes |
| Aggregates (counts, averages) | yes if each group has ≥ 5 people and no salary/review data | same, salaries only on own team aggregates ≥ 5 | yes |
| `employee_private` (NIR, IBAN, address, phone, personal e-mail, medical) | **never** | **never** | **never** |
| `app_config` (secrets) | **never** | **never** | **never** |

The chatbot only ever runs **read-only** `SELECT` statements.
