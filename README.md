# Student Reports

A web app for generating per-student assessment report PDFs. Teachers pick a student and subject, record rubric-based results, and the backend renders a PDF report. Admins manage the organisation structure, users and bulk student imports.

- **Backend:** FastAPI, SQLAlchemy 2, PostgreSQL, Alembic, JWT auth, ReportLab (PDF)
- **Frontend:** Next.js 16, React 19, Tailwind 4

## Data this application holds

> **This repository contains no data.** The database lives only in PostgreSQL. SQL dumps and backups are git-ignored on purpose, because a real deployment stores **personal data about students (children)** and must be handled accordingly.

### Hierarchy

```
Organization -> Lab -> School -> Subject / Batch -> Student -> Report
```

| Table | What it stores | Sensitivity |
|---|---|---|
| `organizations` | Partner organisations (id, name) | Low |
| `labs` | Labs run under an organisation | Low |
| `schools` | Schools in a lab: name, medium of instruction | Low |
| `subjects` | Subjects taught at a school, per academic year | Low |
| `batches` | Class batches at a school for a subject, per academic year | Low |
| `students` | **Student ID, full name**, school, batch, subject, academic year | **Personal data (minors)** |
| `reports` | **Per-student assessment**: selected phases, rubric answers/scores (JSON), teacher remark, status (`draft`/`generated`), and the generated **PDF** (base64 in the DB) | **Personal data (minors)** |
| `users` | Staff accounts: **email, bcrypt password hash**, role (`superadmin`/`admin`/`teacher`), assigned org/lab | Personal data + credentials |
| `report_jobs` | Progress of background "generate all drafts" runs: batch, who started it, counts, error messages (student names) | Low |
| `login_attempts` | Failed logins (lowercased email, client IP, time) used to throttle brute-force attempts; cleared on success | Low (contains emails) |
| `rubric_subjects`, `rubric_phases`, `rubric_questions`, `rubric_responses` | The assessment rubric: subjects, phases, questions, answer options and scores | Low |

Reports are stored once, as base64 text in `reports.pdf_base64`, and served on demand from `GET /report/{id}/pdf`.

### Access model

Roles are `superadmin`, `admin` and `teacher`. The JWT carries role, org and lab. Access is scoped by organisation and lab (see `backend/routes/access.py`):

- superadmin, and an admin with no org/lab: unrestricted
- admin or teacher with an org and/or lab: limited to it
- teacher with nothing assigned: no access

### Sessions

The browser app signs in with an **httpOnly cookie** (`access_token`, 8 hours): JavaScript, and therefore any XSS, cannot read it. `localStorage` only holds display hints (role, email), never a credential; the server decides every permission, and `withAuth` asks `GET /auth/me` on each protected page.

- **CSRF:** because browsers attach cookies automatically, every state-changing request authenticated by cookie must carry `X-Requested-With: XMLHttpRequest` (the frontend's axios client adds it). Browsers cannot add that header on a cross-site request unless the API's CORS policy allows the origin.
- **Scripts and API clients** can send `Authorization: Bearer <token>` instead (no CSRF header needed) and get the token from `POST /auth/login` with the header `X-Auth-Mode: bearer`.
- `POST /auth/logout` expires the cookie. The token itself is stateless and stays valid until it expires, so a copied token is not revoked by logging out.
- **Deployment:** serve the app and the API over HTTPS on the **same registrable domain** (e.g. `app.example.com` and `api.example.com`) and keep the defaults (`COOKIE_SAMESITE=lax`, `COOKIE_SECURE=auto`: Secure unless every CORS origin is localhost). Completely separate domains need `COOKIE_SAMESITE=none` and `COOKIE_SECURE=true`, and some browsers block such third-party cookies. `CORS_ORIGINS` must list the exact frontend origin(s). Set `COOKIE_DOMAIN=.example.com` if the cookie must be shared across subdomains.

### Login protection

- 5 failed logins for one email in 15 minutes lock that email for the rest of the window (HTTP 429); 30 failures from one IP are blocked too. A successful login or an admin password reset clears the lock.
- Unknown emails are throttled and take the same time to answer as wrong passwords, so the login can't be used to discover which emails exist.
- Passwords must be 12-72 characters.
- Behind a reverse proxy the client IP is the proxy's. Run uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy ip>` so the per-IP limit sees real addresses.

## Generating PDFs

One PDF takes about 30 ms, so `POST /report/generate` and `/report/generate-from-draft/{id}` stay synchronous and return the PDF. `POST /report/generate-all-drafts/{batch_id}` starts a **background job** and returns `202` with a `job_id` at once; poll `GET /report/jobs/{job_id}` for `status` (`queued`, `running`, `done`, `failed`), `total`, `completed`, `failed` and `errors`.

- Each draft is committed on its own, so progress survives a crash and one bad draft only fails itself.
- One active job per batch: starting it again returns the running job (`already_running: true`).
- Job state is in the `report_jobs` table, so any worker can answer status requests. Jobs run on a 2-thread pool inside the API process that received the request.
- If the process dies, the job stays `running` until it has made no progress for 15 minutes, then it is reported `failed`; start it again to finish the remaining drafts.

## Pagination and list limits

- **Tables** (`GET /admin/students`, `GET /report/filter`): `page` (from 1) and `limit` (students: default 50, max 200; reports: default 20, max 100). They return `{students|reports, total, page, pages}`. `/admin/students` also filters by `org_id`, `lab_id`, `school_id`, `academic_year`, `subject_id`, `batch_id` and `search`.
- **Plain lists** (`/admin/organizations|labs|schools|subjects|batches`, `/auth/users`, `/report/all`): still a JSON array, but capped by `limit` (default and max 1000; users and `/report/all` 500) with `offset`. The full size is in the `X-Total-Count` response header, which CORS exposes.
- `GET /teacher/search-student` returns at most 20 matches (`limit` up to 50).
- Out-of-range values (`limit` over the max, `page` below 1) return 422.

## Bulk import (Excel/CSV)

`POST /admin/bulk-import` is **all-or-nothing** by default: if any row has a problem (missing field, outside the admin's org/lab, a lab/school/batch that already belongs to a different parent), nothing is written and every problem is returned so the file can be fixed and re-uploaded. Add `?skip_errors=true` to import the valid rows and report the rest. Each row is atomic either way, and imports run one at a time. Students already in a batch are reported as skipped, not as errors.

## Running locally

### Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # fill in POSTGRES_URL, SECRET_KEY, SUPERADMIN_EMAIL/PASSWORD (all required, no defaults; weak ones are rejected)
alembic upgrade head        # creates the schema; the app refuses to start otherwise
uvicorn main:app --reload --port 8000
```

More detail (migrations, adopting an existing database) is in [backend/README.md](backend/README.md).

### Frontend

Needs Node 20.9 or newer.

```bash
cd frontend
cp .env.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev
```

## Tests

`cd backend && pip install -r requirements-dev.txt && pytest` runs 150 tests against a throwaway database (see [backend/README.md](backend/README.md#tests)).

## Further reading

- [DECISIONS.md](DECISIONS.md): architecture and design decisions
