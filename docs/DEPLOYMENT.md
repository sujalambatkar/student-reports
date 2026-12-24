# Deploying on AWS (one EC2 server + RDS PostgreSQL)

Target layout:

```
                       DNS A records (same parent domain)
   app.example.com ─┐
   api.example.com ─┴──► EC2 (Elastic IP) ── Docker Compose ─┬─ caddy     :80/:443  HTTPS, reverse proxy
                                                              ├─ frontend  :3000     Next.js (internal only)
                                                              ├─ backend   :8000     FastAPI (internal only)
                                                              └─ migrate   (one-shot) applies DB migrations
                                                  │
                                                  └──► RDS PostgreSQL 16 (private; port 5432 from the EC2 only)
```

The repository contains **no data**. A new deployment starts with an empty database containing only the superadmin
created from `SUPERADMIN_EMAIL` / `SUPERADMIN_PASSWORD`. After the first login the admin uploads the **rubric**
(Admin page → Rubric Upload; the *Template* button downloads an example) and then imports students with
**Bulk Import**. Reports cannot be generated until a rubric exists.

## What was verified, and what was not

Verified (a throwaway copy of this exact stack on a laptop, driven with a real browser): both images build; the
`migrate` service applies all migrations to an empty database; the backend and frontend become healthy; Caddy
proxies both hostnames; login works across `app.` and `api.` subdomains with an `httpOnly` same-site cookie;
rubric upload, bulk import, background PDF generation and PDF download work inside the containers; the login
limiter sees the real client IP behind the proxy; logout revokes the session.

**Not verifiable without an AWS account:** the real Let's Encrypt certificate (needs your DNS and open ports 80/443),
RDS connectivity and TLS, security groups, and the EC2 instance's resources. Treat the first deployment as a staging
run and walk through the checklist at the end.

## 1. Choose names

Pick two hostnames that share a **registrable domain**, e.g. `app.example.com` (frontend) and `api.example.com`
(backend). This matters: the login session is a same-site cookie, which only flows between sibling subdomains of one
domain. Two unrelated domains (such as `*.vercel.app` + `*.onrender.com`) will log in and then fail with 401.

## 2. RDS PostgreSQL

- Engine PostgreSQL 16, instance `db.t4g.micro` or `db.t4g.small` to start (it holds the PDFs too, so give storage
  room: about 30 KB per generated report, 20 GB is plenty to begin with; enable storage autoscaling).
- **Not publicly accessible.** Put it in the same VPC as the EC2 server; its security group allows inbound `5432`
  **from the EC2 security group only**.
- Encryption at rest on, automated backups on (retention 7-14 days), deletion protection on, Multi-AZ if the budget
  allows. Create a database `reports` and a dedicated user for the app (not the master user).
- The connection string goes in `.env` as
  `POSTGRES_URL=postgresql+psycopg://reports_app:PASSWORD@<endpoint>:5432/reports?sslmode=require`
  (a plain `postgresql://` also works). URL-encode special characters in the password.

## 3. EC2 server

- Ubuntu 24.04 LTS or Amazon Linux 2023. **`t3.small` (2 GB RAM) is the practical minimum**: the frontend is built on
  the server (`next build` needs about 1.5 GB). On `t3.micro` add swap, or build images elsewhere and pull them.
  A 20 GB gp3 disk is enough. Upgrade the instance type later if traffic grows.
- Attach an **Elastic IP** so the DNS record survives restarts.
- Security group inbound: `80` and `443` from anywhere; `22` only from your own IP (or use SSM Session Manager and
  open no SSH port). Nothing else; the app containers are not published to the host.
- Install Docker Engine and the Compose plugin (<https://docs.docker.com/engine/install/>), then add your user to the
  `docker` group.

## 4. DNS

Create **A records** for `app.example.com` and `api.example.com` pointing to the Elastic IP, and wait until
`dig +short app.example.com` returns it. Caddy requests the certificates on first start and needs this to be true,
and ports 80 and 443 reachable from the internet.

## 5. Deploy

```bash
git clone <repository-url> student-reports && cd student-reports     # needs GitHub access (deploy key or token)
cp .env.example .env
python3 -c "import secrets; print(secrets.token_hex(32))"            # paste as SECRET_KEY
nano .env                                                            # APP_ORIGIN, API_ORIGIN, POSTGRES_URL, SECRET_KEY, SUPERADMIN_*
chmod 600 .env
docker compose up -d --build
```

`up` runs the `migrate` service first (it applies Alembic migrations and exits), then starts the backend (which
refuses to run against an outdated schema), the frontend and Caddy. Check:

```bash
docker compose ps                         # backend and frontend "healthy", migrate "Exited (0)"
docker compose logs migrate               # the migrations applied
curl -s https://api.example.com/health    # {"status":"ok"}
```

Open `https://app.example.com`, sign in as the superadmin, **change nothing else yet**, and upload the rubric.

## 6. Releasing updates

```bash
git pull
docker compose up -d --build
```

Migrations run automatically on `up`. **Take an RDS snapshot first** when the release contains a new migration
(`backend/alembic/versions/`): Migrations 0002 and 0006 refuse to run, changing nothing, if existing data breaks the
new rule, and tell you which rows; others cannot be undone without the snapshot. Changing `API_ORIGIN` needs the
`--build` (the frontend bakes the API address into its JavaScript at build time).

## 7. Operations

| Task | How |
|---|---|
| Logs | `docker compose logs -f backend` (also `frontend`, `caddy`, `migrate`) |
| Restart | `docker compose restart backend` |
| Backups | RDS automated backups; also take a manual snapshot before risky releases. Test a restore once. |
| Rotate `SECRET_KEY` | edit `.env`, `docker compose up -d`; everyone is signed out. |
| Certificates | Caddy renews them automatically; keep the `caddy_data` volume (do not run `down -v`). |
| Disk | `docker system df`; `docker image prune` after updates. |
| Monitoring | Start with CloudWatch alarms on the EC2 (CPU, status checks) and RDS (CPU, free storage, connections), and an uptime check on `/health`. |

Limits of the single-server design: batch PDF jobs run inside the backend process (a restart during a job leaves it
`running` until it is reported `failed` after 15 minutes; start it again to finish the rest), and one EC2 server is a
single point of failure. RDS backups protect the data; rebuilding the server from this repository takes minutes.

## 8. Troubleshooting

| Symptom | Likely cause |
|---|---|
| Browser: "blocked by CORS policy" | `APP_ORIGIN` does not exactly match the address bar origin (scheme, host, `www.`, port). |
| Login succeeds, every next request is 401 | Cookie not stored or sent: the two hostnames are not under one registrable domain, the site is on plain `http://`, or `COOKIE_*` was overridden. |
| App calls `localhost:8000` | Frontend built without `API_ORIGIN`; fix `.env` and `docker compose up -d --build`. |
| Caddy cannot get a certificate | DNS does not point at the server yet, or ports 80/443 are blocked (security group, firewall). See `docker compose logs caddy`. |
| Backend exits at start: "schema is at revision ..." | The `migrate` service failed; read `docker compose logs migrate`. |
| Backend cannot reach the database | RDS security group does not allow the EC2 security group on 5432, wrong endpoint or password, or `sslmode`. |
| Login answers 429 | The login limiter (5 failures per email per 15 minutes); wait, or reset via a superadmin. |

## 9. First-deployment checklist

- [ ] DNS for both hostnames resolves to the Elastic IP; `https://api.…/health` returns `{"status":"ok"}`.
- [ ] Logging in at `https://app.…` works and stays logged in after a page reload.
- [ ] RDS is not publicly accessible; its security group only allows the EC2 security group.
- [ ] `.env` is `chmod 600`, not committed, and the superadmin password is unique and 12+ characters.
- [ ] Rubric uploaded; a sample import and a generated PDF look right.
- [ ] An RDS snapshot restore has been tried at least once.
- [ ] Decided who may access the database and backups (it holds personal data about children).
