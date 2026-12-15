# Developer Setup Guide

This document explains how to set up and run Dristi for local development.

## Docker-based development

The easiest way to develop is with the provided Docker Compose file. It starts PostgreSQL, Redis, the Django dev server, Dramatiq workers, and an S3-compatible Rustfs object store for media uploads.

```bash
# Copy environment variables
cp .env.example .env

# Build and start all services
docker compose -f docker/docker-compose.yml up -d --build

# View logs
docker compose -f docker/docker-compose.yml logs -f

# Run a management command
docker compose -f docker/docker-compose.yml exec web python manage.py <command>
```

Common management commands:

```bash
# Run migrations
docker compose -f docker/docker-compose.yml exec web python manage.py migrate

# Create a superuser
docker compose -f docker/docker-compose.yml exec web python manage.py createsuperuser

# Open a Django shell
docker compose -f docker/docker-compose.yml exec web python manage.py shell

# Make migrations after model changes
docker compose -f docker/docker-compose.yml exec web python manage.py makemigrations
```

### Seeding initial data

Reference data the application needs in every environment is seeded with the
`seed` command (spec 0025), not data migrations. Run it once after migrating;
it is insert-only, so re-running is safe:

```bash
docker compose -f docker/docker-compose.yml exec web python manage.py seed /data/seed/core/
docker compose -f docker/docker-compose.yml exec web python manage.py seed /data/seed/kerala/configurations.toml
```

See [data/seed/README.md](../data/seed/README.md) for what `core/` contains.
OTP login, registration approval, scrutiny checks and hearing notifications
all need it. The second command seeds the state code (`KL`) that request
numbers need; a Gujarat or Punjab & Haryana stack seeds its own folder's
`configurations.toml` instead.

### Resetting the database after the migration reset (spec 0036)

The migrations were deleted and regenerated, and their data moved to
`data/seed/core/`. A database migrated before that no longer matches the
migration files. Drop it and start again (this deletes all local data,
including admin users):

```bash
docker compose -f docker/docker-compose.yml down -v   # drops the postgres_data volume
docker compose -f docker/docker-compose.yml up -d --build
docker compose -f docker/docker-compose.yml exec web python manage.py seed /data/seed/core/
docker compose -f docker/docker-compose.yml exec web python manage.py seed /data/seed/kerala/configurations.toml
```

Without Docker, drop and recreate the database, then run `python manage.py migrate`
and `python manage.py seed ../data/seed/core/ ../data/seed/kerala/configurations.toml`. Reload any other data you use
(locations, `example/`) afterwards.

On a local or test stack, also make your superuser a bar-ID approver so
bar-ID update requests can be routed. Create the superuser with mobile number
`+919999999999`, then:

```bash
docker compose -f docker/docker-compose.yml exec web python manage.py seed /data/seed/local/
```

Then sign in as the superuser and accept the current terms
(`POST /api/v1/users/me/terms/` with `{"terms_accepted": true}`). Approvers
pass the same API gates as everyone (spec 0010 RQ-1), and `createsuperuser`
records no terms, so its approval queue is refused (`E01007`) until it does.
Advocate and clerk registrations are approved by court staff instead (see
`data/seed/README.md`, *Registration approvers*).

### Loading location data (pincode pre-fill)

The repository ships no location data. Address forms pre-fill district and
state from a pincode only once the locations are loaded, so whoever sets up an
environment does this once, seeding the states, districts and pincodes from
TOML with the `seed` command (spec 0025):

1. Get `states.toml`, `districts.toml` and `pincodes.toml` from the
   [`dristi-be-experiments`](https://github.com/pucardotorg/dristi-be-experiments)
   repo, which also holds the one-time CSV-to-TOML converter that builds them
   from the India Post directory.
2. Seed them, in order (states first, then districts, then pincodes):

   ```bash
   docker compose --env-file .env -f docker/docker-compose.yml exec web python manage.py seed --dry-run states.toml districts.toml pincodes.toml
   docker compose --env-file .env -f docker/docker-compose.yml exec web python manage.py seed states.toml districts.toml pincodes.toml
   ```

Seeding is insert-only, so re-running is safe. See
[data/seed/README.md](../data/seed/README.md) for the file format.

Until this is done, every pincode lookup returns 404 and users type district
and state by hand.

Once the stack is running:

- API root: http://localhost:8000/api/v1/
- Admin: http://localhost:8000/admin/ (create superuser first: `make superuser`)
- Health check: http://localhost:8000/health/
- Rustfs console: http://localhost:9001/ (credentials: `admin` / `admin123`)
- MailHog (email testing): http://localhost:8025
- Adminer (database UI): http://localhost:9090
- Dramatiq Dashboard: http://localhost:8080

## Local development without Docker

1. Create a virtual environment and install dependencies:

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r src/requirements/local.txt
   ```

2. Copy `.env.example` to `.env` and start PostgreSQL, Redis, and an S3-compatible object store locally (for example, Rustfs or any S3-compatible service).

3. Run migrations, seed the initial data and start the dev server:

   ```bash
   cd src
   python manage.py migrate
   python manage.py seed ../data/seed/core/ ../data/seed/kerala/configurations.toml
   python manage.py runserver
   ```

## Running tests

Tests use pytest with the `config.settings.test` settings module. CI runs them
on PostgreSQL, matching production; without `DATABASE_URL` they fall back to
in-memory SQLite, where PostgreSQL-only lookups (such as JSONField `contains`)
fail.

```bash
cd src
pytest

# Same database as CI, via the docker-compose `db` service (credentials from
# .env.example); pytest creates and drops a separate test_dristi database
DATABASE_URL=postgres://dristi:secret@localhost:5432/dristi pytest
```

### Test coverage

Coverage settings live in the root `pyproject.toml`: `src/` is measured,
`tests/`, `migrations/` and `settings/` are left out, and the run fails if total
coverage is below **85%**. CI runs the same command and uploads the result to
Codecov, which reports on each pull request.

Without Docker, from `src/`:

```bash
pytest --cov=. --cov-config=../pyproject.toml --cov-report=term-missing
```

With Docker: the container only mounts `src/`, so copy `pyproject.toml` in
first:

```bash
docker compose -f docker/docker-compose.yml cp pyproject.toml web:/tmp/pyproject.toml
docker compose -f docker/docker-compose.yml exec web pytest --cov=. --cov-config=/tmp/pyproject.toml --cov-report=term-missing
```

`term-missing` lists the uncovered line numbers of each file; use
`--cov-report=html` instead for a browsable report in `src/htmlcov/`.

## File uploads and media storage

Media uploads are stored in the S3-compatible object store configured by the `S3_*` environment variables. When running the Docker stack, the `rustfs` service is used automatically. If any `S3_*` variable is left blank, Django falls back to the local filesystem.

See `.env.example` for the default S3 settings.

## Linting and formatting

This project uses [Ruff](https://docs.astral.sh/ruff/).

```bash
cd src
ruff check .
ruff format .
```

## Background jobs

Dramatiq workers run as a separate `worker` service. Example tasks are defined in `src/apps/core/tasks.py`.

Enqueue a task from code:

```python
from apps.core.tasks import send_welcome_email

send_welcome_email.send("user@example.com")
```

To run a job on a timetable (`@cron`) or once after a delay
(`send_with_options(delay=...)`), see
[Scheduled and delayed jobs](../README.md#scheduled-and-delayed-jobs) and
[spec 0026](../spec/0026-dramatiq-crontab.md).

Monitor the worker logs:

```bash
docker compose -f docker/docker-compose.yml logs -f worker
```
