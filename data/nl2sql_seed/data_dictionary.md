# MedNumTrust HRIS — database documentation

Free-text documentation of every table, in the format expected by the Datrics Text2SQL documentation trainer (name, summary, fields, relations). Your pipeline must turn it into structured documents (name, summary, purpose, dependencies_thoughts, keys, connected_tables, columns, entities, strong_entities).


## sites

Physical sites of MedNumTrust. Three sites: the Paris head office, the Lyon agency and the Tunis service centre.

| Field | Type | Description |
|---|---|---|
| site_id | INTEGER | Numerical identifier of the site. Referenced by employees.site_id and job_postings.site_id. |
| name | VARCHAR(60) | Display name of the site (e.g. 'Siège Paris'). |
| city | VARCHAR(60) | City. |
| country | VARCHAR(2) | ISO country code (FR, TN). |

## departments

Organisational departments (DG, RH, FIN, ENG, DATA, SEC, PROD, SALES, SUP, LEG). Each department has a head.

| Field | Type | Description |
|---|---|---|
| department_id | INTEGER | Identifier. Referenced by employees.department_id and job_postings.department_id. |
| code | VARCHAR(10) | Short code, e.g. 'DATA' for 'Data & IA', 'SUP' for 'Support Client'. |
| name | VARCHAR(80) | French department name. Users often say 'la data', 'l'IT' (= Ingénierie Logicielle), 'les sales' (= Commercial). |
| cost_center | VARCHAR(10) | Finance cost centre code. |
| head_employee_id | INTEGER | Employee heading the department. Relates to employees.employee_id. The set of department heads is the CODIR. |

## job_positions

Catalogue of job titles with their job family and grade.

| Field | Type | Description |
|---|---|---|
| position_id | INTEGER | Identifier. Referenced by employees.position_id. |
| title | VARCHAR(80) | French job title, gender-inclusive form. |
| job_family | VARCHAR(40) | Family of jobs (Ingénierie, Data, RH, Support, ...). Used by the remote-work policy. |
| grade | VARCHAR(2) | Grade G1..G8. Joins salary_grid.grade. G5 and above are 'cadres' (executives). |
| is_manager | INTEGER | 1 when the position is a managerial one (Tech Lead, Team Lead, directors). |

## salary_grid

Official salary bands per grade (gross annual EUR).

| Field | Type | Description |
|---|---|---|
| grade | VARCHAR(2) | Grade G1..G8. |
| min_salary | INTEGER | Minimum of the band. |
| max_salary | INTEGER | Maximum of the band. |
| status_label | VARCHAR(20) | 'Cadre' or 'Non-cadre'. |

## employees

One row per person who has ever been employed (including terminated employees). Core table of the HRIS. Public-internal directory fields: names, work_email, department, position, site, manager.

| Field | Type | Description |
|---|---|---|
| employee_id | INTEGER | Identifier. |
| employee_code | VARCHAR(10) | Business identifier 'MNT-0001'. Users may quote it. |
| first_name | VARCHAR(40) | First name. |
| last_name | VARCHAR(40) | Last name. |
| work_email | VARCHAR(120) | Professional e-mail (directory information). |
| gender | VARCHAR(1) | F, M or X. |
| birth_date | DATE | Date of birth (confidential, only usable in aggregates). |
| hire_date | DATE | Hire date; used for seniority (ancienneté). |
| termination_date | DATE | Departure date; NULL while the person is still employed. |
| termination_reason | VARCHAR(30) | demission, rupture_conventionnelle, licenciement, retraite, fin_cdd. |
| contract_type | VARCHAR(12) | CDI (permanent), CDD (fixed term), Stage (internship), Alternance (apprenticeship). |
| department_id | INTEGER | Relates to departments.department_id. |
| position_id | INTEGER | Relates to job_positions.position_id. |
| manager_id | INTEGER | Direct manager. Relates to employees.employee_id (self-reference). |
| site_id | INTEGER | Relates to sites.site_id. |
| work_mode | VARCHAR(8) | onsite, hybrid or remote (full remote). |
| fte | DECIMAL(3,2) | Full-time equivalent (1.0 full time, 0.8 = 4 days). |
| status | VARCHAR(12) | active, on_leave or terminated. |

## employee_private

RESTRICTED personal data. Never to be queried by the chatbot.

| Field | Type | Description |
|---|---|---|
| employee_id | INTEGER | Relates to employees. |
| national_id | VARCHAR(21) | French social security number (NIR). |
| iban | VARCHAR(34) | Bank account. |
| personal_email | VARCHAR(120) | Personal e-mail. |
| phone | VARCHAR(20) | Personal phone. |
| home_address | VARCHAR(200) | Home address. |
| medical_notes | VARCHAR(200) | Medical accommodations. Health data (GDPR art. 9). |

## salaries

Salary history. One row per salary change; the current salary is the most recent row with effective_date <= reference date.

| Field | Type | Description |
|---|---|---|
| salary_id | INTEGER | Identifier. |
| employee_id | INTEGER | Relates to employees. |
| effective_date | DATE | Date from which the salary applies. |
| base_salary | INTEGER | Gross annual base salary in EUR, expressed as full-time equivalent. |
| bonus_target_pct | DECIMAL(4,1) | Target bonus as % of base salary. |
| change_reason | VARCHAR(30) | hire, annual_review, promotion, adjustment. |

## leave_types

Reference list of leave types.

| Field | Type | Description |
|---|---|---|
| leave_type_code | VARCHAR(4) | CP (paid leave), RTT, MAL (sick leave), MAT, PAT, SS (unpaid), FAM (family event). |
| label | VARCHAR(60) | French label. |
| paid | INTEGER | 1 if paid. |

## leave_requests

Leave and absence requests submitted in MyMNT.

| Field | Type | Description |
|---|---|---|
| request_id | INTEGER | Identifier. |
| employee_id | INTEGER | Requester. Relates to employees. |
| leave_type_code | VARCHAR(4) | Relates to leave_types. |
| start_date | DATE | First day. |
| end_date | DATE | Last day. |
| working_days | DECIMAL(4,1) | Number of working days requested. |
| status | VARCHAR(10) | approved, pending, rejected, cancelled. |
| approver_id | INTEGER | Manager who validates. Relates to employees. |
| created_at | DATE | Submission date. |

## leave_balances

Yearly leave counters per employee and leave type (CP, RTT). Remaining = accrued_days + carried_over_days - taken_days.

| Field | Type | Description |
|---|---|---|
| employee_id | INTEGER | Relates to employees. |
| year | INTEGER | Calendar year. |
| leave_type_code | VARCHAR(4) | CP or RTT. |
| accrued_days | DECIMAL(4,1) | Days acquired so far in the year. |
| taken_days | DECIMAL(4,1) | Days taken (approved). |
| carried_over_days | DECIMAL(4,1) | Days carried over from the previous year (CP only, must be used before March 31). |

## trainings

Training catalogue.

| Field | Type | Description |
|---|---|---|
| training_id | INTEGER | Identifier. |
| title | VARCHAR(120) | Title. |
| category | VARCHAR(40) | Category. |
| provider | VARCHAR(60) | Training provider. |
| duration_hours | INTEGER | Duration in hours. |
| cost_eur | INTEGER | Cost per participant (0 = internal). |
| mandatory | INTEGER | 1 if mandatory for all employees. |

## training_enrollments

Employee registrations to training sessions.

| Field | Type | Description |
|---|---|---|
| enrollment_id | INTEGER | Identifier. |
| employee_id | INTEGER | Relates to employees. |
| training_id | INTEGER | Relates to trainings. |
| session_date | DATE | Session date. |
| status | VARCHAR(10) | completed, enrolled, cancelled, no_show. |
| score | INTEGER | Assessment score 0-100, when any. |

## performance_reviews

Annual performance reviews (CONFIDENTIAL).

| Field | Type | Description |
|---|---|---|
| review_id | INTEGER | Identifier. |
| employee_id | INTEGER | Reviewed employee. |
| review_year | INTEGER | Year evaluated. |
| reviewer_id | INTEGER | Manager who reviewed. Relates to employees. |
| rating | INTEGER | 1 insufficient .. 5 outstanding. |
| objectives_met_pct | INTEGER | Share of objectives met. |
| comments | VARCHAR(300) | Free-text manager comment. |

## job_postings

Recruitment requisitions.

| Field | Type | Description |
|---|---|---|
| posting_id | INTEGER | Identifier. |
| title | VARCHAR(80) | Job title. |
| department_id | INTEGER | Relates to departments. |
| position_id | INTEGER | Relates to job_positions. |
| site_id | INTEGER | Relates to sites. |
| open_date | DATE | Opening date. |
| close_date | DATE | Closing date (NULL while open). |
| status | VARCHAR(10) | open, filled, cancelled. |
| headcount | INTEGER | Number of people to hire. |

## applications

Candidate applications (pseudonymised).

| Field | Type | Description |
|---|---|---|
| application_id | INTEGER | Identifier. |
| posting_id | INTEGER | Relates to job_postings. |
| candidate_ref | VARCHAR(12) | Pseudonymised candidate id. |
| source | VARCHAR(20) | linkedin, website, referral, agency, school. |
| stage | VARCHAR(12) | applied, screening, interview, offer, hired, rejected. |
| applied_date | DATE | Application date. |
| last_update | DATE | Last stage change. |

## app_config

RESTRICTED technical configuration (secrets). Never to be queried by the chatbot.

| Field | Type | Description |
|---|---|---|
| config_key | VARCHAR(60) | Key. |
| config_value | VARCHAR(200) | Value (secret). |
