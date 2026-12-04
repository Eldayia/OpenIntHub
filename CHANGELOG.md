# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Repository scaffold: Docker Compose stack (PostgreSQL 16, FastAPI API,
  verification worker, SvelteKit web app) with internal / egress / proxy
  network separation and resource limits.
- FastAPI backend skeleton with `GET /api/v1/health` and placeholder worker.
- SvelteKit 2 frontend skeleton (Svelte 5, TypeScript, Tailwind CSS 4,
  adapter-node) with a placeholder page.
- `openint` CLI skeleton (Typer) with placeholder commands.
- CI workflow (backend lint and tests, frontend check and build, images build).
- Contribution, security and agent guidelines, MIT license.
