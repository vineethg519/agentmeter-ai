# Local development guide

## Quick start
Prerequisites: Git and Docker with Compose v2. For a fresh clone only, copy `.env.example` to `.env`, configure a URL-safe database password and an administrator token using the [credentials guide](CREDENTIALS.md). Preserve existing `.env` files. From the repository root:

```sh
docker compose up --build --wait
docker compose exec -T api /opt/venv/bin/alembic upgrade head
docker compose exec -T api /opt/venv/bin/alembic check
curl --fail http://localhost:8000/health
curl --fail http://localhost:8000/ready
```
Open http://localhost:3000 and http://localhost:8000/docs. Expect readiness only once Postgres responds. Stop with `docker compose down`; adding `-v` permanently removes local DB data. Change the sample password before use; use URL-safe alphanumeric characters because the Compose connection string interpolates it. This is a loopback-only development setup, not a hardened server.

## Local tests
Python 3.12 and uv; Node 22 and pnpm 10.11.0.
```sh
cd apps/api
uv sync --no-install-project
uv run --no-sync ruff check .
uv run --no-sync pytest
cd ../web
pnpm install --no-frozen-lockfile
pnpm typecheck
pnpm test
pnpm build
```
Dependency versions are initial candidates, not audited. Generate and commit uv.lock and pnpm-lock.yaml after successful resolution; then switch installs to locked mode before release. CI currently resolves dependencies on each run.

## Engineering decisions
- Monorepo keeps cross-language contracts and PR review together; independent package environments avoid forcing one toolchain onto both applications.
- FastAPI exposes separate liveness (/health) and readiness (/ready). Readiness checks Postgres with a timeout; liveness remains independent.
- Next.js server component checks API readiness server-side, avoiding public internal URLs and cross-origin browser requests.
- Compose provides service DNS, readiness dependencies, persistent storage and loopback-only host bindings. Postgres has no published port.
- Non-root application containers and no embedded secrets beyond the explicitly local example password. No hosted account or paid AI calls are needed for the fixture demos; authenticated telemetry ingestion is implemented.
- CI runs backend and frontend unit tests separately and a full Compose smoke test. Tests mock readiness failures and exercise the real DB in smoke.
- The dashboard uses React and plain CSS for project analytics and nested traces.
- SQLAlchemy models and Alembic migrations manage the schema; psycopg also supports the connectivity probe.
- CI checks source changes; a passing workflow does not replace deployment-specific security review or local performance measurement. See the [complete verification guide](RELEASE_CHECKLIST.md).

## Database schema
After building the API image, run `docker compose run --rm --no-deps api /opt/venv/bin/alembic upgrade head` with the database running. See [database guide](DATABASE.md) for migration testing and safety. Readiness still checks connectivity only.

## Project credentials
See [credentials guide](CREDENTIALS.md) for local admin token generation, project key issuance and revocation. The admin API is disabled until a valid token is configured.
