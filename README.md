# Student Reports

A web app for generating per-student assessment report PDFs. Teachers pick a student and subject, record rubric-based results, and the backend renders a PDF report. Admins manage the organisation structure, users and bulk student imports.

- **Backend:** FastAPI, SQLAlchemy 2, PostgreSQL, Alembic, JWT sessions in an httpOnly cookie, ReportLab (PDF)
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
| `users` | Staff accounts: **email, bcrypt password hash**, role (`superadmin`/`admin`/`teacher`), assigned org/lab, `token_version` (session revocation) | Personal data + credentials |
| `report_jobs` | Progress of background "generate all drafts" runs: batch, who started it, counts, error messages (student names) | Low |
| `login_attempts` | Failed logins (lowercased email, client IP, time) used to throttle brute-force attempts; cleared on success | Low (contains emails) |
| `rubric_subjects`, `rubric_phases`, `rubric_questions`, `rubric_responses` | The assessment rubric: subjects, phases, questions, answer options and scores | Low |

Reports are stored once, as base64 text in `reports.pdf_base64`, and served on demand from `GET /report/{id}/pdf`.

### Access model

Roles are `superadmin`, `admin` and `teacher`. The JWT only identifies the user; role, org and lab are read from the `users` row on every request, so changes apply at once. Access is scoped by organisation and lab (see `backend/routes/access.py`):

- superadmin, and an admin with no org/lab: unrestricted
- admin or teacher with an org and/or lab: limited to it
- teacher with nothing assigned: no access

### Sessions

The browser app signs in with an **httpOnly cookie** (`access_token`, 8 hours): JavaScript, and therefore any XSS, cannot read it. `localStorage` only holds display hints (role, email), never a credential; the server decides every permission, and `withAuth` asks `GET /auth/me` on each protected page.

- **CSRF:** because browsers attach cookies automatically, every state-changing request authenticated by cookie must carry `X-Requested-With: XMLHttpRequest` (the frontend's axios client adds it). Browsers cannot add that header on a cross-site request unless the API's CORS policy allows the origin.
- **Scripts and API clients** can send `Authorization: Bearer <token>` instead (no CSRF header needed) and get the token from `POST /auth/login` with the header `X-Auth-Mode: bearer`.
- **Revocation:** a token is only a pointer to a user row. Each request checks that the account still exists and that the token's `tv` (token version) equals `users.token_version`; role and org/lab are read from the row, not the token. `POST /auth/logout` expires the cookie **and** bumps the version, so a copied token stops working at once; so does a password reset (`/auth/reset-password`), and a deleted user loses access immediately (tokens also carry the row id, so re-creating the same email does not revive them). Revocation is per user: logging out ends that user's sessions on every device. Costs one indexed user lookup per request. Logout only revokes when it is authenticated like any other request (cookie requests need the `X-Requested-With` header), so it cannot be forged cross-site.
- **Deployment:** see [Deploying: CORS, cookies and the API URL](#deploying-cors-cookies-and-the-api-url).

### Deploying: CORS, cookies and the API URL

Cookie login only works when the browser is willing to send the cookie on requests from the app to the API. Three settings have to agree:

| Setting | Where | Rule |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | frontend, **build time** | The backend's public origin, e.g. `https://api.example.com` (no path, no trailing slash). It is inlined into the JavaScript bundle by `next build`; changing it later, or setting it only when running `next start`, does nothing. **Change it = rebuild.** `next build` refuses to run when it is missing or malformed (otherwise the bundle would silently call `http://localhost:8000`). In Docker, pass it as a build `ARG`, not only as a runtime env var. |
| `CORS_ORIGINS` | backend, runtime | Exact frontend origin(s), comma-separated: `https://app.example.com`. Scheme and host only: no path, no `*` (credentialed requests reject wildcards). Whitespace and a trailing `/` are tolerated; malformed values stop the backend at startup. Include the `www.` variant or any preview URL if users reach the app that way, since each origin must be listed. |
| `COOKIE_SAMESITE` / `COOKIE_SECURE` / `COOKIE_DOMAIN` | backend, runtime | See below. |

**Same site is the supported setup.** Serve the app and the API from the same registrable domain (`app.example.com` + `api.example.com`) over HTTPS and keep the defaults (`COOKIE_SAMESITE=lax`, `COOKIE_SECURE=auto`, which is Secure unless every origin is localhost).

**Pitfalls**

- *Different registrable domains* (e.g. `myapp.vercel.app` + `myapi.onrender.com`; the platform's public-suffix list makes each subdomain its own "site"): `lax` cookies are not sent on cross-site `fetch`/XHR, so login succeeds and the next request is `401`. Fix by putting both under one custom domain. `COOKIE_SAMESITE=none` + `COOKIE_SECURE=true` is a last resort, because Safari and Chrome's third-party-cookie restrictions may still drop it.
- *Plain `http://` in production*: `Secure` cookies are never stored. Use HTTPS on both ends; never set `COOKIE_SECURE=false` outside local development.
- *Cookie shared across subdomains*: set `COOKIE_DOMAIN=.example.com` only if another subdomain must read the session; otherwise leave it unset (host-only is tighter).
- *Reverse proxy*: forward `Origin` untouched, don't add a second `Access-Control-Allow-Origin`, and run uvicorn with `--proxy-headers` (see Login protection).
- *Symptoms*: a browser console "blocked by CORS policy" or a preflight without `Access-Control-Allow-Origin` means `CORS_ORIGINS` doesn't exactly match the page's origin; login works but every later call is `401` means the cookie isn't being stored or sent (SameSite/Secure/domain).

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
- In the UI, the admin Students tab, the overview "Students" card (Previous/Next, "Showing 51–100 of 130") and the Reports page all page through the server.
- Out-of-range values (`limit` over the max, `page` below 1) return 422.

## Bulk import (Excel/CSV)

`POST /admin/bulk-import` is **all-or-nothing** by default: if any row has a problem (missing field, outside the admin's org/lab, a lab/school that already belongs to a different parent, or a batch name already used in that school for a different subject), nothing is written and every problem is returned so the file can be fixed and re-uploaded. Add `?skip_errors=true` to import the valid rows and report the rest. Each row is atomic either way, and imports run one at a time. Students already in a batch are reported as skipped, not as errors.

In the admin page the **"Skip bad rows and import the rest"** checkbox next to Upload sends `skip_errors=true` (off by default). A cancelled import shows "Nothing was imported" with every problem listed; a partial import shows the result counts plus the rows that were not imported.

**Batch names are unique per school** (case-insensitive), so two schools can both have `Robotics_2025_G7B_B1`. New batches get the id `<school_id>_<name>`; batches created earlier keep their old name-only id, and imports and `POST /admin/batches` find them by school + name. The database enforces it (`uq_batches_school_name`).

## Repository layout

```
backend/        FastAPI API, Alembic migrations, tests, Dockerfile
frontend/       Next.js app, Dockerfile
deploy/         Caddyfile (HTTPS reverse proxy)
docs/           DECISIONS.md (design decisions), DEPLOYMENT.md (AWS guide)
docker-compose.yml, .env.example    production stack and its settings
.github/workflows/ci.yml            CI: backend tests, frontend type check, Docker image builds
```

The repository holds no student data. A new database starts with only the superadmin from `SUPERADMIN_EMAIL` / `SUPERADMIN_PASSWORD`; an admin uploads the rubric and then bulk-imports students.

## Deploying

Target: one EC2 server running Docker Compose (Caddy + frontend + backend) with RDS PostgreSQL. In short: `cp .env.example .env`, fill it in, `docker compose up -d --build`. Migrations run automatically. Full steps, DNS, security groups and troubleshooting are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). For a local trial with a bundled database: `docker compose --profile local-db up --build` (see `.env.example`).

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

`NEXT_PUBLIC_API_URL` is read when the app is **built**: `npm run build` fails if it is missing, and changing it later needs a rebuild (see [Deploying](#deploying-cors-cookies-and-the-api-url)).

## Tests

`cd backend && pip install -r requirements-dev.txt && pytest` runs 235 tests against a throwaway database (see [backend/README.md](backend/README.md#tests)). The frontend has no automated tests; its checks are `npx tsc --noEmit` and, before a release, a manual click-through (login, logout, upload, pagination, PDF job).

### Continuous integration

`.github/workflows/ci.yml` runs on pushes to `main` and on pull requests: **backend** `pytest` against a `postgres:16` service container (this also applies every migration to an empty database) and **frontend** `npm ci` + `tsc --noEmit` on Node 22. ESLint is not run in CI yet because of the existing lint errors below.

## Known issues

- **Lint:** `npx eslint .` reports 93 problems (84 errors, 9 warnings), mostly `no-explicit-any` and `react-hooks/set-state-in-effect` in `app/admin`, `app/teacher`, `app/reports`, `app/users`, `lib/withAuth.tsx`. `lib/api.ts` is clean. Once these are fixed, add `npm run lint` to the CI frontend job.
- **Teacher page:** the "Bulk Import Students → Upload File" card always fails for teachers (the endpoint is admin-only, 403) and the page can only say "Import failed — check your file format!". Hide the card for teachers or show the server's message.
- **Teacher page:** a session revoked while Quick Search is in use logs an uncaught `Request failed with status code 401` in the console; the redirect to `/login` still works.
- **Reports page:** before drafts are generated, each draft appears twice (in the "pending" panel and as a "Draft" card).
- **Logout** ends the user's sessions on every device (see decision 14 in docs/DECISIONS.md).
- Bulk import derives `school_id` from the school name alone, so school names are still globally unique ids (batch names are not).

## Further reading

- [docs/DECISIONS.md](docs/DECISIONS.md): architecture and design decisions
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): deploying on AWS (EC2 + RDS + Docker + Caddy)
