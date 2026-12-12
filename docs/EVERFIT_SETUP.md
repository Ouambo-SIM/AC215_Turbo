# EverFit.ai — one-time setup (accounts, app database, secrets)

This is done **once**. Accounts and connections live in your existing Supabase
database, so they survive restarts, `docker compose down`, cluster shutdowns and
redeployments. Nothing in this procedure is committed to Git: `secrets/turbo.env`
is git-ignored and passwords are stored only as Argon2id hashes in the database.

## 1. Add the application database connection string

In the Supabase dashboard of the project that already holds `Drift_Dataset`:
**Connect → Session pooler** (IPv4; works from Docker and GKE). Copy the URI and put
your database password in it. Add it to `secrets/turbo.env`:

```
EVERFIT_DATABASE_URL=postgresql://postgres.<project-ref>:<db-password>@aws-0-<region>.pooler.supabase.com:5432/postgres
```

`postgresql://`, `postgres://` and `postgresql+psycopg://` are all accepted. If your
password contains special characters (`@ : / ? #`), URL-encode them.

## 2. Create the application tables

Open **Supabase → SQL Editor**, paste the whole of
[`db/everfit_app_schema.sql`](../db/everfit_app_schema.sql) and run it. It is safe to
run again later.

It creates the schema `everfit_app` with five tables (`users`, `workspaces`,
`model_versions`, `jobs`, `audit_events`). Nothing in `public` (`sales_records`,
`Drift_Dataset`) is touched. Row Level Security is enabled with no policies and the
Supabase API roles get no privileges, so these tables cannot be read through the
public Supabase API: only the backend's database connection can use them.

## 3. Generate the session and encryption secrets

From the repository root:

```bash
uv sync --locked --python 3.13
```

```bash
uv run python scripts/generate_secrets.py
```

This adds `EVERFIT_SESSION_SECRET` and `EVERFIT_ENCRYPTION_KEY` to `secrets/turbo.env`
only if they are empty, and never prints their values. Keep `EVERFIT_ENCRYPTION_KEY`
stable: if it changes, stored database connections cannot be decrypted (users simply
reconnect their database).

## 4. List the authorized accounts and set their passwords

Add the four presenter addresses to `secrets/turbo.env` (comma separated):

```
EVERFIT_AUTHORIZED_EMAILS=first@school.edu,second@school.edu,third@school.edu,fourth@school.edu
```

Check the connection, then set every password (hidden prompt, typed twice; at least
12 characters). Every account in the list becomes a trusted presenter (may upload
`.pkl`/`.joblib` models):

```bash
uv run python scripts/manage_users.py check-db
```

```bash
uv run python scripts/manage_users.py setup-all
```

Other commands:

| Command | Purpose |
|---|---|
| `uv run python scripts/manage_users.py set-password EMAIL --trusted` | Create one account or change its password |
| `uv run python scripts/manage_users.py list` | Accounts, trust and lock status (never hashes) |
| `uv run python scripts/manage_users.py disable EMAIL` / `enable EMAIL` | Block or restore an account |

Each person then signs in on the website with their email and password and gets a
private workspace.

## 5. Run locally

```bash
docker compose -f src/app/docker-compose.integration.yml up -d --build --wait
```

Open <http://127.0.0.1:8080>, sign in, click **Connect Database**, enter the Supabase
URL, an API key (a read-only key is recommended) and the table (default
`Drift_Dataset`), then choose the demo model or upload a trusted model.

## Environment variables added by EverFit.ai

| Variable | Required | Format / default |
|---|---|---|
| `EVERFIT_DATABASE_URL` | yes | Supabase session-pooler Postgres URI (step 1) |
| `EVERFIT_SESSION_SECRET` | yes | ≥ 32 random characters (generated) |
| `EVERFIT_ENCRYPTION_KEY` | yes | Fernet key (generated) |
| `EVERFIT_AUTHORIZED_EMAILS` | recommended | comma-separated emails allowed to sign in |
| `EVERFIT_SESSION_HOURS` | no | `8` |
| `MAX_CONCURRENT_AGENT_RUNS` | no | `3` simultaneous agent runs across all users |
| `EVERFIT_MAX_UPLOAD_MB` | no | `150` |
| `EVERFIT_DEMO_MODEL_URI` | no | defaults to `REFERENCE_MODEL_URI` (copied per workspace, never modified) |
| `EVERFIT_MODEL_STORE_URI` | no | `gs://<reference-model bucket>/everfit/workspaces` |
| `EVERFIT_COOKIE_SECURE` | set by deployment | `0` in local Compose (http), `1` in the cluster |
| `EVERFIT_TRUST_PROXY` | set by deployment | `1` behind nginx |
| `EVERFIT_LOCAL_DEV_UPLOADS` | set by deployment | `1` in local Compose, always `0` in the cluster |

Users' own Supabase URLs and keys are **not** environment variables: each user enters
them in the app. Keys are encrypted with `EVERFIT_ENCRYPTION_KEY` before they are stored
and are never returned to the browser, logged or written to artifacts.

## Security notes

- Only `https://<20-character-ref>.supabase.co` URLs are accepted, and the host must
  resolve to public addresses (server-side request forgery protection).
- The app only reads the monitoring table (`select`, newest 1,000 rows).
- Sign-in: 5 failed attempts lock an account for 15 minutes; each client IP gets at
  most 20 attempts per 10 minutes per backend replica.
- Sessions are signed, expiring, `HttpOnly`, `SameSite=Strict` cookies (also `Secure`
  in the cluster). State-changing requests must carry the `X-EverFit-Request` header.
- The backend never deserializes model files. Agent runs load only the demo model or
  files uploaded by trusted presenters. The agent process holds the decryption key it
  needs to read its own workspace's connection, so pickle uploads remain limited to
  trusted presenters.
