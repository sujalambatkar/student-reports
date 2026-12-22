# Architectural Decisions

## Project Structure

```
student-report-app/
│
├── DECISIONS.md                        ← This file
│
├── backend/                            ← FastAPI Python backend
│   ├── main.py                         ← App entry point, router mounting, CORS, DB init, superadmin seed
│   ├── .env                            ← Environment variables (not committed to git)
│   ├── .env.example                    ← Template for environment variables
│   │
│   ├── models/
│   │   ├── pg_database.py              ← SQLAlchemy engine + session setup
│   │   └── pg_models.py                ← All database table definitions (ORM models)
│   │
│   ├── schemas/
│   │   └── report_schema.py            ← Pydantic models for report request validation
│   │
│   ├── routes/
│   │   ├── auth.py                     ← Login, JWT, user creation, role guards
│   │   ├── admin.py                    ← CRUD for orgs/labs/schools/subjects/batches/students, bulk import, rubric upload
│   │   ├── teacher.py                  ← Read-only cascading dropdowns (scoped by teacher's org/lab)
│   │   └── report.py                   ← PDF generation, save draft, generate from draft, report filtering
│   │
│   ├── assets/
│   │   └── grok_logo.png               ← Logo embedded in generated PDFs
│   │
│
└── frontend/                           ← Next.js 16 TypeScript frontend
    ├── app/
    │   ├── layout.tsx                  ← Root layout
    │   ├── page.tsx                    ← Root route — auth-aware redirect to /login or dashboard
    │   ├── login/
    │   │   └── page.tsx                ← Login page
    │   ├── teacher/
    │   │   └── page.tsx                ← Teacher assessment form (fill rubric, save draft, generate PDF)
    │   ├── admin/
    │   │   └── page.tsx                ← Admin panel (manage orgs/labs/schools/students/rubrics)
    │   ├── reports/
    │   │   └── page.tsx                ← View, filter, download, and manage generated reports
    │   └── users/
    │       └── page.tsx                ← User management (create/delete/reset password)
    │
    ├── lib/
    │   ├── api.ts                      ← Axios instance with auth interceptors + all API call functions
    │   ├── auth.ts                     ← localStorage helpers for token/role/email/org/lab
    │   └── withAuth.tsx                ← HOC that guards pages by role, redirects if unauthorized
    │
    └── .env.local                      ← NEXT_PUBLIC_API_URL (not committed to git)
```

---

## Database Tables

```
organizations       org_id, org_name
labs                lab_id, lab_name, org_id
schools             school_id, school_name, lab_id, medium
subjects            subject_id, subject_name, school_id, academic_year
batches             batch_id, batch_name, school_id, subject_id, academic_year
students            student_id, student_name, school_id, academic_year, subject_id, batch_id

users               email, password (bcrypt), role, assigned_org_id, assigned_lab_id, created_by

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

## 2. Auth: JWT stored in localStorage, not cookies

**Decision:** On login, the server issues a signed JWT. The frontend stores it in `localStorage` and attaches it as a `Bearer` token on every Axios request via an interceptor.

**Why:**
- Cookies require CSRF protection and same-site configuration for cross-origin deployments. Since the frontend and backend are on different ports/domains, cookie auth is more complex.
- `localStorage` + `Authorization: Bearer` header is straightforward for a REST API consumed by a single-page app.
- The Axios response interceptor automatically clears localStorage and redirects to `/login` on any 401, so expired tokens are handled globally without per-request logic in any component.

**Trade-off:** localStorage is vulnerable to XSS. Acceptable here because this is an internal tool with no user-generated HTML rendered unsanitized.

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
- `withAuth(Component, allowedRoles[])` — HOC that checks localStorage on mount and redirects if role not in allowed list. Prevents teachers from seeing the admin page client-side.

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

**Trade-off:** base64 is about 33% larger than raw bytes. Moving to a `BYTEA` column would remove that, but needs a schema migration (the app has no migration tool yet). `pdf_path` is kept as an unused legacy column for the same reason.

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

**Trade-off:** the foreign keys reference the string `*_id` columns (not the integer primary keys) so no application code or API payload changed. The `rubrics` table is a leftover that no model uses; it is excluded from migrations.

---

## 6. Draft/Generate Split

**Decision:** Two separate endpoints — `POST /report/save-draft` and `POST /report/generate`. Both write to the same `reports` table, differentiated by a `status` column (`"draft"` vs `"generated"`).

**Why:**
- Teachers may assess a student across multiple sessions. Save lets them persist partial work.
- Using the same table means the reports page filter (`GET /report/filter`) returns both drafts and generated reports in one query — no separate draft store.
- `POST /report/generate-from-draft/{id}` reconstructs `ReportData` from the stored JSONB, generates the PDF, updates `status` to `"generated"` in-place.
- `POST /report/generate-all-drafts/{batch_id}` loops all drafts in a batch and generates PDFs sequentially, capturing per-student errors without aborting the whole batch.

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

**Decision:** Each teacher user has `assigned_org_id` and `assigned_lab_id` stored on their `User` row. These are embedded into the JWT payload at login and used by teacher routes to filter data.

**Why:**
- Without scoping, a teacher could fetch students from any school in the system.
- Embedding org/lab in the JWT means every request is self-contained — no extra DB lookup to find "which org does this teacher belong to."
- `GET /teacher/organizations` returns only the teacher's org. `GET /teacher/labs/{org_id}` returns only the teacher's lab. Scoping cascades down the filter chain.

---

## 9. Org Hierarchy: Org → Lab → School → Subject/Batch → Student

**Decision:** Five-level hierarchy. Every entity has a string ID (not an integer FK) as its public identifier.

**Why:**
- Real-world structure: an organization (NGO/company) runs multiple labs, each lab is assigned to one or more schools, each school runs subjects per academic year, grouped into batches of students.
- String IDs (e.g. `SS-GNR-267A`) are human-readable and match physical lab codes used in the field. Integer auto-increment IDs are used internally as PK but not exposed in the API.
- Academic year is not a separate entity — it's a string field on subjects/batches/students, keeping the schema flat.

---

## 10. Bulk Import: Excel with Pandas, Auto-ID Generation

**Decision:** Admin can upload an `.xlsx` file to create orgs, labs, schools, subjects, batches, and students in one shot. Student IDs are auto-generated server-side.

**Why:**
- Field teams register hundreds of students at once. A manual form per student is impractical.
- Pandas reads the Excel, validates required columns, and processes row-by-row. Rows that fail (duplicate, missing field) are collected as errors/skipped and returned — the import does not abort on first failure.
- Student ID format: `SS-{SCHOOL_ABBR}-{GRADE}-{NNNN}` (e.g. `SS-GNR-267A-0001`). Abbreviation is computed from school name initials; sequence is the next available number for that prefix. This ensures IDs are stable and meaningful to field staff.

---

## 11. Frontend State: Local useState Chains, No Global Store

**Decision:** No Redux, Zustand, or Context. Each page manages its own state with `useState` and `useEffect` chains.

**Why:**
- Each page (teacher form, admin panel, reports) is completely independent. There is no shared state between pages.
- The teacher form has a cascading filter chain: selecting org → fetches labs → selecting lab → fetches schools → etc. This is naturally expressed as `useEffect` hooks that depend on the upstream selection.
- Adding a global store would add complexity with no benefit since data is not shared across pages.

---

## 12. Root Route: Auth-Aware Redirect

**Decision:** `/` does not render any UI. It checks localStorage for a token and role, then `router.replace()`s to `/teacher`, `/admin`, or `/login`. A spinner is shown during the check.

**Why:**
- On deployment, the first page a user sees should be the login screen, not a landing page with unprotected links.
- `router.replace()` (not `push()`) means the redirect does not add to browser history — the user can't press Back to get to the blank root route.

---

## 13. No Database Migrations: Manual ALTER TABLE

**Decision:** SQLAlchemy's `Base.metadata.create_all()` runs on startup to create tables that don't exist. For changes to existing tables (adding columns), raw `ALTER TABLE` SQL is run manually.

**Why:**
- Alembic migrations add operational overhead (migration files, version tracking, rollback scripts) that isn't justified for a small team iterating fast.
- `create_all()` is safe to run on every startup — it's a no-op if the table already exists.
- The trade-off is that adding a column requires remembering to run the ALTER manually on the production database. This has been the pattern throughout development (e.g. `ALTER TABLE reports ADD COLUMN teacher_remark TEXT`, `ALTER TABLE reports ADD COLUMN status VARCHAR DEFAULT 'generated' NOT NULL`).
