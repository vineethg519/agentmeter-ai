# Project credentials — issue #3

## Design
The local administrator is configured by the operator with a high-entropy token, separate from project ingestion keys. Missing or malformed admin configuration fails closed. The admin token is compared in constant time and is not stored in the database. This is a single-operator MVP, not a multi-user identity system.

Project keys use secrets.token_urlsafe(32): 256 bits of randomness with an am_pk_ prefix. Only SHA-256 digests are stored; password stretching is unnecessary for uniformly random 256-bit secrets. The prefix differentiates the credential types; it is not secret. The plaintext is returned once on issuance with Cache-Control: no-store, never in a list endpoint. Operators must store it securely. Lost keys must be replaced.

Each request looks up the digest and checks revoked_at; there is no auth cache, so new requests after committed revocation fail. In-flight requests are not cancelled. Revocation is an atomic update scoped by project and key ID, retaining the initial timestamp on repeat calls. Admin can manage all projects; project keys can only establish their own project identity. Future ingestion must use the authenticated principal, never a body-supplied project ID.

Database sessions are request-scoped, with rollback/cleanup on failure. For this first local iteration the engine is also request-scoped, sacrificing connection reuse; move to a lifespan-managed shared pool before load testing. Database errors return a generic 503. Do not expose the service beyond loopback without TLS, stronger admin identity, rate limits and deployment review.

## API
| Method | Path | Auth |
|---|---|---|
| POST | /api/v1/projects | Admin |
| GET | /api/v1/projects | Admin (first 100) |
| POST | /api/v1/projects/{project_id}/keys | Admin |
| DELETE | /api/v1/projects/{project_id}/keys/{key_id} | Admin |
| GET | /api/v1/auth/verify | Project key |

Missing, invalid or revoked credentials return 401; unknown project/key returns 404; missing admin configuration or unavailable database returns 503. No key listing, expiration, fine-grained scopes, audit log or user accounts yet. Rotation = issue replacement, update agent configuration, then revoke old key.

## Local setup
Generate a token on your own machine:
```sh
python -c "import secrets; print('am_admin_' + secrets.token_urlsafe(32))"
```
Set AGENTMETER_ADMIN_TOKEN to the generated value in the ignored root .env file. Never commit or share it. Recreate the API container after changing it.
```sh
docker compose up -d db
docker compose build api
docker compose run --rm --no-deps api /opt/venv/bin/alembic upgrade head
docker compose up --build --wait
```
Use local Swagger at http://localhost:8000/docs: enter the admin token under AdminBearer, create a project and issue a key. Enter the returned api_key under ProjectBearer to verify identity. The two schemes are separate; paste tokens without the Bearer prefix. Revoke by project ID and key ID using AdminBearer; verify with revoked key must return 401. Avoid screenshots or logs containing credentials.

Tests cover random key format, digest storage, admin configuration, missing/wrong/revoked credentials, cross-project revocation, idempotent revocation, and credential separation. Real PostgreSQL integration tests use disposable agentmeter_test only. CI/runtime results still require verification.

## Diagnostics
Database failures log only a fixed operation label, exception class and validated five-character SQLSTATE (or unknown). No exception message, traceback, SQL, parameters, token, digest or connection URL is logged by this helper. Client response remains generic 503. SQLAlchemy hides parameters and uses a three-second connection timeout. For example, SQLSTATE 42P01 indicates an undefined table; check Alembic current and upgrade head. Review logs with docker compose logs --tail=100 api. Other infrastructure logging must be reviewed independently.
