# HomeIndex

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Docker%20Compose-2496ed" />
  <img alt="Backend" src="https://img.shields.io/badge/backend-FastAPI%20%2B%20uv-009688" />
  <img alt="Frontend" src="https://img.shields.io/badge/frontend-SvelteKit-ff3e00" />
  <img alt="Database" src="https://img.shields.io/badge/database-PostgreSQL%2019-4169e1" />
  <img alt="Tests" src="https://img.shields.io/badge/tests-pytest%20%2B%20vitest-16a34a" />
</p>

`HomeIndex` is a self-hosted, LAN-only web app for labeling storage containers with QR codes and browsing their contents from a phone or desktop browser.

Each container gets a permanent code and a printable QR label. Scan a label with any phone camera to open a mobile-friendly view of that container's room, tags, description, and photos — no app or internet access is required. Production deployment and service management are handled by [home-server-setup](https://github.com/dflaten/home-server-setup).

## Table Of Contents

- [Overview](#overview)
- [Status](#status)
- [Documentation](#documentation)
- [Development Setup](#development-setup)

## Overview

| Icon | Item | Details |
| --- | --- | --- |
| 🧠 | App | LAN-only container inventory and QR label manager |
| 🛠 | Stack | FastAPI (Python 3.14, `uv`) + SvelteKit + PostgreSQL 19 |
| 🏷 | Labels | Six-label print sheets, permanent `AA-BB` container codes, and colour backgrounds |
| 📦 | Containers | Rooms, tags, colours, descriptions, and captioned/ordered photos |
| 🔎 | Search | Full-text search plus room and tag filters, or exact code lookup |
| 📱 | Scan view | Mobile scan page and full-size photo viewer served through Nginx |
| 🧪 | Validation | Backend `pytest`, frontend `vitest`, and production builds |
| 🚀 | Deployment | Managed in [home-server-setup](https://github.com/dflaten/home-server-setup) |

All traffic stays on the local network. Nginx fronts the app, the SvelteKit frontend talks to the FastAPI backend, and the backend stores container data in PostgreSQL while keeping uploaded images on a mounted volume.

```mermaid
flowchart LR
    U[User on LAN<br/>Phone or Desktop Browser]

    subgraph H[Docker Host]
        N[Nginx<br/>Reverse Proxy]
        F[Frontend<br/>SvelteKit]
        B[Backend API<br/>FastAPI]
        D[(PostgreSQL)]
        I[(Image Storage Volume)]
    end

    U -->|HTTP / scan / app| N
    N --> F
    N --> B
    F -->|Server-side API calls| B
    B --> D
    B --> I
```

## Status

HomeIndex currently supports:

- Generating and printing new sheets of six QR labels, saving the containers before printing
- Browsing a dashboard with full-text search, advanced room/tag filters, pending labels, and documented containers
- Managing rooms, tags, and colour options
- Editing containers in a three-step flow: name/description, room/tags/colour, and images
- Uploading photos, selecting a primary photo, editing captions, and ordering images
- Scanning a QR label to open the read-only mobile view with a link to edit container details
- Looking up containers by their code

HomeIndex is intentionally LAN-only and single-user: there is no authentication or HTTPS, and it should not be exposed to the public internet.

Production deployment, environment configuration, and startup at boot are managed by [home-server-setup](https://github.com/dflaten/home-server-setup) through its `scripts/homeindex-compose.sh` launcher.

## Documentation

- [Home server setup](https://github.com/dflaten/home-server-setup) — production deployment, environment configuration, and service management
- [Agent and maintainer notes](AGENTS.md) — repository layout, development workflows, git worktrees, dependency updates, and database maintenance
- [.env.example](.env.example) — runtime environment variables for standalone Compose runs
- [Migration notes](AGENTS.md#migrating-from-containerscan) — upgrading an existing deployment from the previous name and configuration

## Development Setup

Recommended local tooling:

- Docker Engine with the Compose plugin
- `uv` for the backend (Python 3.14 is provisioned automatically)
- Node.js LTS with `npm` for the frontend
- `make` for common repo tasks

Install local backend and frontend dependencies once per checkout:

```bash
make setup
```

Common repo tasks:

```bash
make dev-build       # build and start the development stack
make dev-down        # stop the development stack
make test            # backend and frontend tests
make frontend-build  # frontend production build
```

Run `make help` to see all available targets. The development stack exposes:

- App through Nginx: `http://localhost`
- Frontend dev server: `http://localhost:3000`
- Backend API: `http://localhost:8000`
- PostgreSQL: `localhost:5432`

The development stack uses fixed ports and a fixed Compose project name. See [AGENTS.md](AGENTS.md) before running it from a git worktree.

For standalone production-style runs, copy `.env.example` to `.env` and use `docker compose up -d --build`. The home deployment is normally managed through [home-server-setup](https://github.com/dflaten/home-server-setup).
