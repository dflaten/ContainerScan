# Agent Notes

HomeIndex is a LAN-only web app for
labeling storage containers with QR codes. The backend is FastAPI + SQLAlchemy
managed with `uv`; the frontend is SvelteKit managed with `npm`. The root
`Makefile` is the canonical entry point for developer commands.

## Layout

- `backend/` - FastAPI app, models, migrations, and tests (`uv`, `pytest`)
- `frontend/` - SvelteKit app and tests (`npm`, `vitest`)
- `deploy/` - Nginx configuration
- `docker-compose.yml` - production stack
- `docker-compose.dev.yml` - development overrides
- `DESIGN.md` - original design notes; some details predate later changes such
  as tags, colours, and print sheets

## Common Commands

```bash
make help              # list all targets
make setup             # install local backend and frontend dependencies
make dev-build         # start the development stack
make dev-down          # stop the development stack
make migrate           # apply database migrations
make migrate-status    # show the current migration version
make migrate-revision MSG="name"  # create a new migration revision
make seed-dev          # seed the development database with sample records
make backend-lint      # ruff checks
make backend-typecheck # ty type checks
make backend-test      # backend tests
make backend-check     # backend lint, type, and test checks
make frontend-test     # frontend tests (single run)
make frontend-build    # frontend production build
make test              # backend and frontend tests
```

Run commands through `make` when a target exists. Do not add ad-hoc package
manager invocations that duplicate a Makefile target.

## Database Migrations

Start the development stack first so PostgreSQL is available, then run
migration commands in the backend container:

- `make migrate` applies all revisions.
- `make migrate-status` shows the current revision.
- `make migrate-revision MSG="describe change"` creates a new revision after
  model changes.
- `make seed-dev` loads sample rooms, labels, and containers.

The backend container also runs `alembic upgrade head` automatically during
startup in the production Compose stack.

## Working in Worktrees

The dev stack has a fixed Compose project name (`homeindex`), so containers,
host ports, and named volumes are shared by every worktree.

- Only one dev stack can run at a time (ports `80`, `3000`, `5432`, `8000`).
- Run Compose-dependent targets (`dev-*`, `migrate*`, `seed-dev`, `logs`, `ps`)
  only from the worktree that owns the running stack. The `check-stack` target
  enforces this; `FORCE=1` overrides it for deliberate takeover or orphan
  cleanup.
- Run `make dev-down` before removing a worktree. Do not run `make dev-reset`
  from another worktree; it deletes the shared database, image, and dependency
  volumes.
- Database schema, seed data, and uploaded images are shared across worktrees.
- Rebuilding the frontend image does not refresh the shared
  `homeindex_frontend_node_modules` volume. After `make update-deps`, remove
  the volume before starting the dev stack:

  ```bash
  make dev-down
  docker volume rm homeindex_frontend_node_modules
  make dev-build
  ```

- A fresh worktree has no local `.venv` or `node_modules`. Run `make setup`
  before local lint, test, or build targets. Docker manages its own copies.
- Keep `.env` local; it is gitignored.

## Deployment

Production deployment and service management are handled by the sibling
[home-server-setup](https://github.com/dflaten/home-server-setup) repository.

- `home-server-setup` holds the production `.env` and invokes this repository's
  `docker-compose.yml` through `scripts/homeindex-compose.sh`.
- Do not duplicate deployment configuration or the `home-server-setup/.env`
  values here.
- `HOMEINDEX_PUBLIC_BASE_URL` must match the durable LAN URL printed into
  QR codes. Changing the hostname or port later leaves existing printed labels
  pointing at the old address.
- The production stack runs its own `docker-compose.yml`; do not use
  `docker-compose.dev.yml` on the server.

## Migrating From ContainerScan

The project was renamed from `ContainerScan`. Existing installs need to update
their runtime configuration:

- Rename environment variables from `CONTAINERSCAN_*` to `HOMEINDEX_*` in
  `.env`; see `.env.example`.
- The Compose project name changed from `containerscan` to `homeindex`, so
  container names and named volumes change. Stop the old stack from its original
  checkout before starting the renamed stack.
- The default database name and user changed to `homeindex`. Keep the existing
  `HOMEINDEX_DB_NAME` and `HOMEINDEX_DB_USER` values in `.env` to reuse an
  existing database, or rename the Postgres role/database before starting.
- The default host paths changed to `/srv/homeindex/...`. Either move the old
  `/srv/containerscan` directories while the stack is stopped or keep the old
  paths in `.env`.
- If using the default named volumes, copy the old `containerscan_db_data` and
  `containerscan_image_data` volume contents to the new `homeindex_*` volumes,
  or restore a database dump and copy the image files.
- The default public URL changed to `http://homeindex.local`. Existing printed
  labels still encode the old URL; keep a DNS alias for the old hostname if
  those labels must remain scannable.
- In `home-server-setup`, update the environment keys, launcher script path, and
  systemd unit as documented in that repository.

## Updating Dependencies

Preview available updates without modifying anything:

```bash
make deps-outdated
```

Update dependencies:

```bash
make update-deps
```

- Backend: runs `uv lock --upgrade` and `uv sync`. Versions are limited by the
  ranges in `backend/pyproject.toml`.
- Frontend: runs `npm-check-updates --target minor -u` and `npm install`, so
  major versions are not crossed.

To allow frontend major version bumps:

```bash
make update-deps-major
```

Backend majors still require manually widening the ranges in
`backend/pyproject.toml`. Major updates can require code changes; after either
update command, always verify and review:

```bash
make test
make frontend-build
git diff
```

Commit both `backend/uv.lock` and `frontend/package-lock.json` with any
dependency changes. If `npm install` fails after `npm-check-updates` rewrites
`package.json`, there is no automatic rollback. Reset the frontend manifests and
retry:

```bash
git checkout -- frontend/package.json frontend/package-lock.json
```

Docker image tags (`postgres`, `nginx`, `python`, `node`) and the pinned `uv`
image in `backend/Dockerfile` are managed manually and are not updated by these
targets.

`npm-check-updates` is pinned in the Makefile via `NCU_VERSION`. Override it only
when you intentionally want a different tool version:

```bash
make update-deps NCU_VERSION=latest
```

## Upgrading PostgreSQL

PostgreSQL major versions are not data-compatible. A data directory created by
an older major will not start on a newer one, so upgrading the `postgres` image
requires moving the old data aside and restoring a logical dump into a fresh
directory. These steps require the host-directory layout configured with
`HOMEINDEX_DB_DATA_LOCATION` (`/srv/homeindex/postgres` in the examples
in `.env.example`). If you run with the default named `db_data` volume instead,
set `HOMEINDEX_DB_DATA_LOCATION` to a host directory before following them.
Plan for downtime; the stack is stopped during the restore.

1. Take a dump while the old database is still running. Run the steps in the
   same shell session so `DUMP` stays set:

   ```bash
   sudo mkdir -p /srv/homeindex/backups
   sudo chown "$(id -u):$(id -g)" /srv/homeindex/backups
   DUMP=/srv/homeindex/backups/homeindex-16-$(date +%F).dump
   docker compose exec -T db sh -c \
     'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$DUMP"
   ls -lh "$DUMP"
   ```

   The dump redirect runs as your user, so the backup directory must be
   writable by you. Confirm the dump is non-empty before continuing.

2. Stop the stack and move the old data directory out of the way:

   ```bash
   docker compose down
   sudo mv /srv/homeindex/postgres /srv/homeindex/postgres-16
   sudo mkdir -p /srv/homeindex/postgres
   ```

   PostgreSQL 18 and newer store data in a versioned subdirectory
   (`19/docker`), so leave the new directory empty.

3. Set the `db` service in `docker-compose.yml` to the new major
   (`postgres:19-alpine` in this repository), then initialize the new cluster:

   ```bash
   docker compose up -d db
   docker compose ps db
   ```

   For PostgreSQL 18 and newer the data volume must be mounted at
   `/var/lib/postgresql`, not `/var/lib/postgresql/data`. This repository uses
   the new path. Wait until the `db` service reports `healthy`.

4. Restore the dump into the new cluster:

   ```bash
   docker compose exec -T db sh -c \
     'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges' \
     < "$DUMP"
   ```

5. Start the rest of the stack and verify:

   ```bash
   docker compose up -d
   docker compose ps
   docker compose exec backend uv run alembic current
   ```

   The backend runs `alembic upgrade head` on startup, so the restored
   `alembic_version` table should already be at `head`.

6. Keep `/srv/homeindex/postgres-16` until you have confirmed the data is
   intact. To roll back, stop the stack, move `postgres` to `postgres-19`, move
   `postgres-16` back to `postgres`, revert the image tag to
   `postgres:16-alpine` and the mount path to `/var/lib/postgresql/data`, and
   start the stack again.

If you use the default named `db_data` volume, the directory move in step 2 does
not apply; switch `HOMEINDEX_DB_DATA_LOCATION` to a host directory before
upgrading, or copy the volume content to a new volume mounted at
`/var/lib/postgresql`. Do not point the new major at the old data directory.
