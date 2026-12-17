# Production Deployment Guide

This document describes how to deploy Dristi in a production environment using Docker Compose.

## Overview

The production stack (`docker/docker-compose.prod.yml`) runs:

- **web**: Gunicorn serving the Django API (2 replicas by default)
- **worker**: Dramatiq background workers (2 replicas by default)
- **scheduler**: enqueues periodic (`@cron`) Dramatiq jobs; 1 replica, a Redis lock keeps a single active instance (spec 0026)
- **db**: PostgreSQL
- **redis**: Redis for cache and the Dramatiq queue
- **rustfs**: S3-compatible object store for media uploads (MinIO by default)
- **nginx**: Reverse proxy and static file server

Images are built and pushed to `ghcr.io/<owner>/dristi` automatically on every push to `main` via `.github/workflows/docker-publish.yml`.

## Prerequisites

- A host with Docker and Docker Compose installed
- Exported production environment variables (see `.env.prod.example`)
- Network access to pull the image from GitHub Container Registry (or build locally)

## Required environment variables

At minimum, export the following on the target host:

```bash
export SECRET_KEY="<generate-a-long-random-secret>"
export ALLOWED_HOSTS="api.example.com"
export CSRF_TRUSTED_ORIGINS="https://api.example.com"
export CORS_ALLOWED_ORIGINS="https://app.example.com"
export DB_PASSWORD="<secure-postgres-password>"
export S3_API_ENDPOINT="http://rustfs:9000"
export S3_BUCKET="dristi-media"
export S3_ACCESS_KEY="<s3-access-key>"
export S3_SECRET_KEY="<s3-secret-key>"
```

See `.env.prod.example` for the full list of supported variables.

## Deploy

1. Pull or build the production image:

   ```bash
   # Pull the latest image from GHCR (requires docker login ghcr.io)
   docker pull ghcr.io/<owner>/dristi:main

   # Or build locally
   docker build -f docker/Dockerfile -t dristi:latest .
   ```

2. Start the stack:

   ```bash
   docker compose -f docker/docker-compose.prod.yml up -d
   ```

3. Run migrations:

   ```bash
   docker compose -f docker/docker-compose.prod.yml exec web python manage.py migrate
   ```

4. Create the first superuser:

   ```bash
   docker compose -f docker/docker-compose.prod.yml exec web python manage.py createsuperuser
   ```

5. Verify the deployment:

   - API health: `https://api.example.com/api/v1/health/`
   - System health: `https://api.example.com/health/`

## The collection desk on court roles

Applies to every deployment that offers offline payment (`offline` is the
default, selectable, or still in `PAYMENT_REGISTERED_PROVIDERS` while being
wound down) or still has offline requests `PENDING`.

The collection desk (recording and cancelling money taken at a court counter)
is checked with court actions held at the establishment of the request's case
(spec 0017 Access): `payments.view_collections`, `payments.record_collection`,
`payments.record_late_collection` and `payments.cancel_collection`. Django
permissions, groups and superuser status grant none of them. A deployment that
used the earlier Django permissions (`view_payment_collection`,
`record_payment_collection`, `record_late_payment_collection`,
`cancel_payment_collection`) loses them on upgrade: without a court role,
nobody can record money taken at the counter, its requests expire, and a late
record is flagged and never credited.

This release declares the court actions and switches the desk to them at
once; spec 0017 Access PY-8's two-release split was skipped because no
deployment offered offline payment at the time. From the deploy until the
steps below are done, the desk refuses everyone, so run them immediately after
deploying:

1. Users admin: select each counter account and run "Convert to employee
   account". A court role is held only by an employee account. A citizen
   account cannot be converted; replace it with a new employee account.
2. Users admin: tick `is_staff` on each counter account. A converted account
   keeps the one it had, but a new employee account has none, and the
   "Collection requests" admin page needs it. This departs from spec 0042's
   default that employees do not use the admin, for counter staff only, until
   a counter screen uses the collection APIs. `is_staff` also lets the account
   see every request in `dristi_requests` (spec 0042).
3. Court roles: add the four actions to a court role, either an existing title
   or a new Fee collector role.
4. Assign that role to each counter account at the establishment.
5. Run the database checks and confirm that `payments.W001` is no longer
   reported:

   ```bash
   docker compose -f docker/docker-compose.prod.yml exec web python manage.py check --database default
   ```

Then remove the old permissions and the `payments` model permissions from the
group that held them (`FEE_COLLECTOR`). Counter staff work in the "Collection
requests" admin page; the `Payment`, `Demand` and `PaymentAttestation` admins
show full payer data and stay with system admins.

## Notes

- The production image runs as a non-root user (`appuser`).
- Static files are collected into the `staticfiles` shared volume on container startup.
- Media uploads are stored in the S3-compatible `rustfs` object store by default. You can point the `s3_*` variables at an external S3-compatible service if preferred.
- HTTPS is enforced via Django security settings. Ensure Nginx or your load balancer terminates TLS and forwards the `X-Forwarded-Proto` header.
