# Architectural Decisions

## Project Structure

```
student-reports/
│
├── README.md                           ← Overview, data held, sessions, deployment, running, tests
├── docs/DECISIONS.md                   ← This file
├── docs/DEPLOYMENT.md                  ← AWS deployment guide (EC2 + RDS + Docker + Caddy)
├── docker-compose.yml, .env.example    ← Production stack (caddy, frontend, backend, migrate) and its settings
├── deploy/Caddyfile                    ← HTTPS reverse proxy for app.<domain> and api.<domain>
├── .github/workflows/ci.yml            ← CI: backend pytest (Postgres service container) + frontend tsc
│
├── backend/                            ← FastAPI Python backend (see backend/README.md)
│   ├── main.py                         ← App entry: schema-revision check, superadmin seed, CORS, routers
│   ├── config.py                       ← Shared settings parsing (CORS_ORIGINS validation)
│   ├── .env / .env.example             ← Environment variables (.env is not committed)
│   ├── alembic.ini, alembic/versions/  ← Migrations 0001-0006 (the schema is owned by Alembic)
│   │
│   ├── models/
│   │   ├── pg_database.py              ← SQLAlchemy engine + session setup
│   │   └── pg_models.py                ← All table definitions (ORM models)
│   │
│   ├── schemas/
│   │   └── report_schema.py            ← Pydantic models for report request validation
│   │
│   ├── routes/
│   │   ├── auth.py                     ← Login (throttled), cookie/Bearer sessions, revocation, users, role guards
│   │   ├── access.py                   ← Org/lab scope + ownership checks used by every route
│   │   ├── admin.py                    ← CRUD for orgs/labs/schools/subjects/batches/students, bulk import, rubric upload
│   │   ├── batch_ids.py                ← Batch identity: unique name per school, old/new id lookup
│   │   ├── pagination.py               ← Page/limit helpers and caps
│   │   ├── teacher.py                  ← Read-only cascading dropdowns (scoped by the user's org/lab)
│   │   └── report.py                   ← PDF generation, drafts, background batch jobs, report filtering
│   │
│   ├── tests/                          ← pytest suite (235 tests, throwaway PostgreSQL database)
│   └── assets/grok_logo.png            ← Logo embedded in generated PDFs
│
└── frontend/                           ← Next.js 16 TypeScript frontend
    ├── next.config.ts                  ← Fails `next build` if NEXT_PUBLIC_API_URL is missing/malformed
    ├── app/
    │   ├── layout.tsx                  ← Root layout
    │   ├── page.tsx                    ← Root route: redirect to /login or the role's dashboard
    │   ├── login/page.tsx              ← Login page
    │   ├── teacher/page.tsx            ← Teacher assessment form (fill rubric, save draft, generate PDF)
    │   ├── admin/page.tsx              ← Admin panel (entities, bulk import, rubrics, paged student lists)
    │   ├── reports/page.tsx            ← View, filter, page through, download and generate reports
    │   └── users/page.tsx              ← User management (create/delete/reset password)
    │
    ├── lib/
    │   ├── api.ts                      ← Axios client (cookie + CSRF header, 401 handling) and typed API calls
    │   ├── auth.ts                     ← localStorage display hints (role/email/org/lab): never a credential
    │   └── withAuth.tsx                ← HOC: asks GET /auth/me, redirects if not logged in or role not allowed
    │
    └── .env.local                      ← NEXT_PUBLIC_API_URL (build-time; not committed)
```

---

## Database Tables

```
organizations       org_id, org_name
labs                lab_id, lab_name, org_id
schools             school_id, school_name, lab_id, medium
subjects            subject_id, subject_name, school_id, academic_year
batches             batch_id, batch_name, school_id, subject_id, academic_year
                    (unique: batch_id; and (school_id, lower(batch_name)) = one name per school)
students            student_id, student_name, school_id, academic_year, subject_id, batch_id

users               id, email, password (bcrypt), role, assigned_org_id, assigned_lab_id, created_by,
                    token_version (bumped to revoke every session of the user)
login_attempts      email, ip, attempted_at (failed logins; brute-force throttling)
report_jobs         batch_id, status, total, completed, failed, errors (background PDF runs)

reports             id, org_id, lab_id, school_id, academic_year, medium,
                    subject_id, subject_name, batch_id, batch_name,
                    student_id, student_name,
                    selected_phases (JSONB), phase_results (JSONB),
                    teacher_remark, pdf_base64 (Text), pdf_filename, (pdf_path: legacy, unused),
                    status ("draft" | "generated"), created_at

rubric_subjects     id, subject_name, has_phases
rubric_phases       id, subject_id (FK), phase_name
rubric_questions    id, phase_id (FK), dimension, question_key, multi_select
rubric_responses    id, question_id (FK), response, score
```

---

## User Roles

| Role | Can Do |
|------|--------|
| `superadmin` | Everything — create admins + teachers, see all data |
| `admin` | Manage entities (orgs/labs/schools/students/rubrics), create teachers within their org/lab |
| `teacher` | Fill assessment forms, save drafts, generate reports — scoped to their assigned org/lab |

---

## 1. Stack: FastAPI + Next.js (App Router) + PostgreSQL

**Decision:** Python backend, React/TypeScript frontend, Postgres database.

**Why:**
- FastAPI gives automatic OpenAPI docs, Pydantic validation, and async support with almost no boilerplate.
- Next.js App Router lets each page be a standalone client component with its own data-fetching logic — no shared global state needed.
- PostgreSQL with JSONB columns lets us store structured rubric question data (`phase_results`, `selected_phases`) without needing a separate NoSQL store. JSONB is indexable and queryable unlike plain JSON text.

---

## 2. Auth: JWT in an httpOnly cookie, CSRF header, server-side revocation

**Decision:** On login the server issues a signed JWT (8 hours) and sets it as an `httpOnly` cookie (`access_token`). JavaScript never sees the token. Scripts and tests can instead ask for the token in the response body (`X-Auth-Mode: bearer`) and send `Authorization: Bearer`. Every state-changing request authenticated by cookie must carry `X-Requested-With: XMLHttpRequest`. `localStorage` holds only display hints (role, email, org, lab). Full rules and deployment settings are in the README (Sessions; Deploying).

**Why:**
- The original design kept the JWT in `localStorage`, readable by any script on the page, so one XSS bug meant stolen sessions. An `httpOnly` cookie cannot be read by JavaScript.
- Browsers attach cookies automatically, so a custom header is required for CSRF defence: a cross-site page cannot add it without a CORS preflight, which only `CORS_ORIGINS` pass. Bearer requests need no header because browsers never add `Authorization` on their own.
- The Axios interceptor still clears the hints and redirects to `/login` on any 401, so expired or revoked sessions are handled in one place.

**Trade-offs:**
- Cookies need same-site deployment (see decision 19): the app and API on one registrable domain over HTTPS. Separate domains need `SameSite=None`, which some browsers block.
- Superseded the earlier decision ("JWT in localStorage"); the revocation mechanism is decision 14.

---

## 3. Role System: Three Roles, Two Levels of Backend Enforcement

**Decision:** Three roles — `superadmin`, `admin`, `teacher` — enforced on both the frontend (`withAuth` HOC) and the backend (FastAPI `Depends` guards).

**Roles:**
- `superadmin` — full access; can create admins and teachers; not deletable
- `admin` — can create teachers, manage entities (orgs/labs/schools/students etc.) within their org/lab
- `teacher` — can fill forms and generate reports only for students in their assigned org/lab

**Backend guards:**
- `require_any_role` — blocks unauthenticated requests (all report + teacher routes)
- `require_admin_or_above` — blocks teachers (all admin routes)
- `require_superadmin` — blocks admins (superadmin-only actions)

**Frontend guard:**
- `withAuth(Component, allowedRoles[])` — HOC that asks `GET /auth/me` on mount and redirects to `/login` if there is no valid session, or away if the role is not in the allowed list. The role it uses comes from the server, not from `localStorage`.

**Why dual enforcement:** Frontend guard is UX only — anyone can call the API directly. The real security is the backend Depends chain on every route.

---

## 4. Rubric Storage: Normalized PostgreSQL Tables, Not a Config File

**Decision:** Rubrics are stored in four normalized tables: `rubric_subjects → rubric_phases → rubric_questions → rubric_responses`.

**Why:**
- A flat file (JSON/Excel) would require redeployment to add a new subject or change scoring. The admin panel allows uploading rubrics at runtime without touching code.
- The normalized schema (`has_phases`, `multi_select`, `dimension`) encodes rubric structure that the teacher form and PDF generator both consume dynamically.
- `has_phases = True` means the subject uses a multi-phase picker (e.g. IoT has phases 1–4). `has_phases = False` means all questions appear at once (e.g. Robotics).
- `multi_select = True` on a question means checkboxes, no scoring, shows "—" in the PDF.

**Trade-off:** Uploading via Excel requires the admin to follow a specific column format. Validated at upload time.

---

## 5. Report Storage: Single Copy in the Database

**Decision:** Each generated PDF is stored once, as base64 text in `reports.pdf_base64`. Nothing is written to disk. List endpoints (`/report/filter`, `/report/all`, `/report/student/{id}`) never load or return the PDF; they return `has_pdf` and `pdf_filename`. A single PDF is fetched on demand with `GET /report/{id}/pdf` (authenticated and scope-checked). `POST /report/generate` and `/generate-from-draft` still return the base64 once so the teacher's browser can save it immediately.

**Why:**
- The previous design kept the PDF twice (DB and `reports_storage/`), which doubled storage and tied deployments to a persistent disk. The save path and download path could also disagree.
- Embedding every PDF in every list response made list pages slow and heavy.
- The database is already backed up and survives redeploys; local disk on most hosts does not.
- JSONB `phase_results` stores the raw teacher answers keyed by phase → question, so a draft can be regenerated into a PDF later without asking the teacher to re-fill the form.

**Trade-off:** base64 is about 33% larger than raw bytes. Moving to a `BYTEA` column would remove that, but would need a data-converting migration. `pdf_path` is kept as an unused legacy column for the same reason.

---

## 5b. Schema Management: Alembic Migrations and Foreign Keys

**Decision:** The schema is owned by Alembic (`backend/alembic/`). `Base.metadata.create_all()` is gone; on startup the app checks the database is at the latest revision and refuses to start otherwise. `0001` is the baseline (the schema as it was, verified identical to the live database); `0002` adds real foreign keys and indexes between organizations → labs → schools → subjects/batches → students → reports, and from users to their assigned org/lab.

**Why:**
- Entities were linked only by string ids, so the database could not prevent orphans; the app's hand-written delete chains were the only guard (and missed reports with a NULL `batch_id`).
- `create_all` never alters existing tables, so any column change on a live database needed manual SQL.

**Rules baked into the foreign keys:**
- `ON DELETE CASCADE` through the org/lab/school/subject/batch/student/report chain, matching the documented "delete ... and all related data" behaviour.
- `ON DELETE RESTRICT` for `users.assigned_org_id` / `assigned_lab_id`: an admin with no org/lab is *unrestricted*, so deleting an org must never silently null an assignment out. The API returns 409 and asks you to reassign or delete the users first.
- A constraint violation that slips through returns HTTP 409 instead of a 500.

**Migrations so far:** `0001` baseline, `0002` foreign keys and indexes, `0003` `login_attempts`, `0004` `report_jobs`, `0005` `users.token_version` (decision 14), `0006` per-school unique batch names (decision 17). `0005` and `0006` were rehearsed on a copy of the real database before use, with a backup taken before the earlier ones; `0002` and `0006` check the existing data first and stop without changing anything if it already breaks the new rule. Tests apply every migration and check that models and migrations agree.

**Trade-off:** the foreign keys reference the string `*_id` columns (not the integer primary keys) so no application code or API payload changed. The `rubrics` table is a leftover that no model uses; it is excluded from migrations.

---

## 6. Draft/Generate Split

**Decision:** Two separate endpoints — `POST /report/save-draft` and `POST /report/generate`. Both write to the same `reports` table, differentiated by a `status` column (`"draft"` vs `"generated"`).

**Why:**
- Teachers may assess a student across multiple sessions. Save lets them persist partial work.
- Using the same table means the reports page filter (`GET /report/filter`) returns both drafts and generated reports in one query — no separate draft store.
- `POST /report/generate-from-draft/{id}` reconstructs `ReportData` from the stored JSONB, generates the PDF, updates `status` to `"generated"` in-place.
- `POST /report/generate-all-drafts/{batch_id}` starts a background job (decision 16) that generates every draft in the batch, capturing per-student errors without aborting the batch.

---

## 7. PDF Generation: Server-Side with ReportLab + Pillow

**Decision:** PDFs are generated entirely on the backend using ReportLab (layout/tables) and Pillow (radar chart image).

**Why:**
- Client-side PDF generation (jsPDF, html2pdf) requires the full rubric data to be on the client and produces inconsistent layout across browsers.
- ReportLab gives precise control over layout, table styling, fonts, and page margins.
- The radar (Competency Profile) chart is drawn with Pillow into an in-memory PNG buffer, then embedded into the ReportLab document as an `Image` — no chart library dependency, no network call to a chart service.
- The chart plots per-dimension average score (total score ÷ question count) on a 0–3 scale, one axis per rubric dimension. Multi-select questions are excluded from scoring and the chart.

---

## 8. Teacher Scoping: Assigned org_id + lab_id on the User Record

**Decision:** Each teacher user has `assigned_org_id` and `assigned_lab_id` stored on their `User` row. Every route filters by them (`routes/access.py`).

**Why:**
- Without scoping, a teacher could fetch students from any school in the system.
- Role and org/lab are read from the user's row on every request (decision 14), not trusted from the JWT, so a re-scoped or deleted user loses the old access immediately. The cost is one indexed lookup per request.
- Scope is enforced by ownership checks on every id a client sends (a lab id, a batch id, a report id), not only on list endpoints.
- `GET /teacher/organizations` returns only the teacher's org. `GET /teacher/labs/{org_id}` returns only the teacher's lab. Scoping cascades down the filter chain.

---

## 9. Org Hierarchy: Org → Lab → School → Subject/Batch → Student

**Decision:** Five-level hierarchy. Every entity has a string ID (not an integer FK) as its public identifier.

**Why:**
- Real-world structure: an organization (NGO/company) runs multiple labs, each lab is assigned to one or more schools, each school runs subjects per academic year, grouped into batches of students.
- String IDs (e.g. `SS-GNR-267A`) are human-readable and match physical lab codes used in the field. Integer auto-increment IDs are used internally as PK but not exposed in the API.
- Academic year is not a separate entity — it's a string field on subjects/batches/students, keeping the schema flat.

---

## 10. Bulk Import: Excel/CSV with Pandas, All-or-Nothing by Default

**Decision:** Admin can upload an `.xlsx` (or CSV) to create orgs, labs, schools, subjects, batches, and students in one shot. Student IDs are generated server-side. By default the import is **all-or-nothing**: if any row has a problem, nothing is written and every problem is returned. `?skip_errors=true` (the "Skip bad rows and import the rest" checkbox in the admin UI) imports the valid rows and lists the rest.

**Why:**
- Field teams register hundreds of students at once. A manual form per student is impractical.
- The earlier design committed row by row, so a failure part-way left a half-imported file that was hard to fix and re-upload (the good rows then came back as "already exists"). All-or-nothing lets the user fix the file and upload it again.
- Each row is its own savepoint either way, so a failing row never leaves a half-created org/lab/school/batch behind, and imports run one at a time (advisory lock) so concurrent uploads cannot collide on generated ids.
- Rows outside the admin's org/lab are errors, not silently imported.
- Student ID format: `SS-{SCHOOL_ABBR}-{GRADE}-{NNNN}` (e.g. `SS-GNR-267A-0001`). Abbreviation is computed from school name initials; sequence is the next available number for that prefix, so IDs stay unique across imports.
- Batches are looked up by school and name (decision 17).

---

## 11. Frontend State: Local useState Chains, No Global Store

**Decision:** No Redux, Zustand, or Context. Each page manages its own state with `useState` and `useEffect` chains.

**Why:**
- Each page (teacher form, admin panel, reports) is completely independent. There is no shared state between pages.
- The teacher form has a cascading filter chain: selecting org → fetches labs → selecting lab → fetches schools → etc. This is naturally expressed as `useEffect` hooks that depend on the upstream selection.
- Adding a global store would add complexity with no benefit since data is not shared across pages.

---

## 12. Root Route: Auth-Aware Redirect

**Decision:** `/` does not render any UI. It reads the role hint from localStorage, then `router.replace()`s to `/teacher`, `/admin`, or `/login`. A spinner is shown during the check. The hint is only for routing: the destination page asks the server (`GET /auth/me`) and sends the user to `/login` if the session is not valid.

**Why:**
- On deployment, the first page a user sees should be the login screen, not a landing page with unprotected links.
- `router.replace()` (not `push()`) means the redirect does not add to browser history — the user can't press Back to get to the blank root route.

---

## 13. (Superseded) No Database Migrations: Manual ALTER TABLE

Originally the app ran `create_all()` on startup and schema changes were manual `ALTER TABLE` statements. This was replaced by Alembic migrations and foreign keys; see decision 5b. The app now refuses to start against a database that is not at the latest revision.

---

## 14. Server-Side Session Revocation: Per-User Token Version

**Decision:** `users.token_version` (integer). Each JWT carries `tv` (the version at issue) and `uid` (the user row id). Every request loads the user and returns 401 unless the account exists, `tv` equals the current version, and `uid` matches the row. `POST /auth/logout` and `POST /auth/reset-password` increment the version; deleting a user removes the row.

**Why:**
- Logout used to only clear the cookie; a copied token stayed valid for 8 hours. The same was true after a password reset or after deleting a user.
- One integer covers every case. The alternative (a token id plus a `revoked_tokens` table) needs a table that grows and a cleanup job, and still needs a second mechanism for password resets.
- `uid` stops a deleted user's old token from working again if the same email is re-created (the version would restart at 0; row ids are never reused).
- The logout request is authenticated like any other (cookie requests need the CSRF header), so another site cannot force-revoke a session.
- Tokens issued before the migration have no `tv` and are read as version 0, so deploying logs nobody out.

**Trade-offs:** logout ends that user's sessions on every device (per-session logout would need a per-token id). One indexed query per request.

---

## 15. Login Throttling, Password Rules and Superadmin Seeding

**Decision:** 5 failed logins per email within 15 minutes lock that email for the rest of the window (HTTP 429 with `Retry-After`); 30 failures from one IP block that IP. Failures are stored in `login_attempts`; a success or an admin password reset clears the email's count. Passwords must be 12-72 bytes. The first superadmin comes only from `SUPERADMIN_EMAIL`/`SUPERADMIN_PASSWORD` (no defaults); weak, placeholder or too-short values stop the app from starting.

**Why:**
- The login had no brute-force protection, and a well-known default superadmin password was seeded when the environment did not set one.
- Unknown emails are throttled and take the same time to answer as wrong passwords (a dummy hash is verified), so the login cannot be used to find out which emails exist.
- 72 is bcrypt's input limit; longer passwords would be silently truncated.

**Trade-off:** an attacker can lock out a known email by failing on purpose for 15 minutes. Accepted over allowing unlimited guessing. Behind a proxy the IP limit needs `--proxy-headers`.

---

## 16. Pagination and Background PDF Jobs

**Decision:** Table endpoints (`/admin/students`, `/report/filter`) take `page` and `limit` and return totals. Plain list endpoints stay arrays but are capped by `limit`/`offset`, with the full size in `X-Total-Count` (exposed to CORS). `POST /report/generate-all-drafts/{batch_id}` returns `202` with a job id and works in the background; the frontend polls `GET /report/jobs/{id}` and shows "Generating done/total".

**Why:**
- Lists were unbounded, so one big import made admin pages load thousands of rows. The admin Students tab, the overview "Students" card and the reports page now page through the server.
- Generating a whole batch inside one request held the request open and risked timeouts. One PDF takes about 30 ms, so single PDFs stay synchronous.
- Job state lives in `report_jobs`, each draft is committed on its own (progress survives a crash, one bad draft fails only itself), and only one job per batch runs at a time.

**Trade-offs:** jobs run on a small thread pool inside the API process that received the request. A dead job is reported `failed` after 15 minutes without progress and can be started again. Moving to a separate worker would need a queue; not justified at this size.

---

## 17. Batch Names Are Unique Per School

**Decision:** A batch name is unique within a school (case-insensitive), enforced by a unique index on `(school_id, lower(batch_name))`. New batches get the id `<school_id>_<name>`. Existing ids are not changed, and lookups go by school and name, which find both old and new ids.

**Why:**
- The id used to be derived from the name alone and is globally unique, so a second school could not have a batch with the same name; bulk import refused the whole file.
- `students.batch_id` and `reports.batch_id` are foreign keys to `batches.batch_id`, and PDFs and bookmarks use it, so rewriting existing ids was risk without benefit. The frontend treats the id as an opaque key.
- Migration `0006` only adds the index, after checking that no school already has duplicate names.

**Not changed:** `school_id` is still derived from the school name in bulk import (it already refuses a name that belongs to another lab).

---

## 18. Tests: Real App, Throwaway Database

**Decision:** The pytest suite runs the real FastAPI app in-process against a PostgreSQL database that the tests create, migrate with Alembic and drop. `backend/.env` is never read; the database name must contain `test`.

**Why:** the rules worth protecting (ownership checks, cascades, transactional import, token revocation) live in the database and the HTTP layer. Mocks would not catch the failures that happened. Using the migrations to build the schema also proves they work on an empty database. Security-relevant changes were checked by deliberately breaking the code and confirming a test fails.

---

## 19. Deployment Configuration: Fail Fast

**Decision:** `CORS_ORIGINS` is parsed in one place (`config.py`): whitespace and trailing slashes are tolerated; `*`, missing schemes, paths or an empty value stop startup. `NEXT_PUBLIC_API_URL` is inlined into the frontend bundle at build time, so `next build` fails if it is missing or not a bare origin. Cookie attributes come from `COOKIE_SECURE` (default: Secure unless every origin is localhost), `COOKIE_SAMESITE` (default `lax`) and `COOKIE_DOMAIN`.

**Why:** the failures were silent. An origin with a trailing slash never matches the browser's `Origin`, a wildcard is rejected on credentialed requests, and a bundle built without the API URL calls `http://localhost:8000` in production. Each shows up in the browser as an opaque CORS or 401 error. The README section "Deploying: CORS, cookies and the API URL" lists the symptoms.

---

## 20. Continuous Integration

**Decision:** GitHub Actions (`.github/workflows/ci.yml`) on pushes to `main` and on pull requests: the backend job runs `pytest` against a `postgres:16` service container (so it also applies every migration to an empty database), and the frontend job runs `npm ci` and `tsc --noEmit`. Permissions are read-only.

**Why:** the 235 tests only protect anything if they run on every change. ESLint is not in CI yet: the project still has 93 lint problems (84 errors, 9 warnings) in files other than `lib/api.ts`, which is clean.

---

## 21. Deployment Topology: Docker Compose on EC2, RDS for the Database

**Decision:** One EC2 server runs Docker Compose with Caddy (automatic HTTPS, reverse proxy), the Next.js frontend (`output: "standalone"`), the FastAPI backend, and a one-shot `migrate` service that runs `alembic upgrade head` before the backend starts. The database is RDS PostgreSQL, outside the stack. The app and API are served from two sibling subdomains (`app.` and `api.`), because the backend and frontend share route names (`/admin`, `/teacher`) and the session cookie needs one registrable domain. The backend exposes `GET /health` (checks the database) for container and proxy health checks, and `config.database_url()` accepts plain `postgresql://` URLs as AWS and most tools produce them. Containers run as non-root users. The repository contains no data: a new database holds only the superadmin from the environment, and the rubric is uploaded in the admin page.

**Why:** the plan was a small EC2 server plus RDS, which Compose covers without extra services. Running migrations as their own service keeps the backend's refusal to start on an outdated schema from becoming a deadlock. Uvicorn runs with `--proxy-headers` so the login limiter sees the client IP, which is safe only because the backend port is not published. Tested on a laptop with a real browser; the real certificate, RDS and x86 build are untested until the first deployment and the CI `docker` job. See [DEPLOYMENT.md](DEPLOYMENT.md).
