#!/bin/sh
# backup.sh - Back up the OpenINT Hub PostgreSQL database.
#
# Usage:
#   docker/backup.sh [OUTPUT_FILE]
#
# OUTPUT_FILE defaults to backups/openint-hub-<UTC timestamp>.sql.gz
# (relative to the repository root). Compose must be able to read the
# project's .env (POSTGRES_USER, POSTGRES_DB).
#
# Status: STUB. The real dump logic (pg_dump through `docker compose exec
# openint-db`, plus the data/ directory and evidence files) comes later.
set -eu

echo "not implemented: OpenINT Hub backup" >&2
echo "usage: $0 [OUTPUT_FILE]" >&2
exit 1
