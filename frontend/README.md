# Frontend

Next.js 16 (App Router), React 19, Tailwind 4. Every page is a client component that talks to the FastAPI backend
with cookie authentication (see the repository README, *Sessions*).

```bash
cp .env.example .env.local     # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev                    # http://localhost:3000   (needs Node 20.9 or newer)
npx tsc --noEmit               # type check (also run in CI)
npm run lint
```

`NEXT_PUBLIC_API_URL` is compiled into the bundle by `next build`, so it must be set when building (the build fails
if it is missing or malformed) and changing it needs a rebuild. `next.config.ts` enables `output: "standalone"`, which
the `Dockerfile` uses to produce a small production image.

Pages: `/login`, `/teacher` (assessment form), `/admin` (master data, imports, rubric), `/reports`, `/users`.
Shared code is in `lib/` (`api.ts` typed API client, `auth.ts` display hints, `withAuth.tsx` route guard).

Note for contributors and coding agents: see `AGENTS.md`, this Next.js version differs from older releases.
