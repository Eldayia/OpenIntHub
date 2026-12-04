#!/bin/sh
# restore.sh - Restore the OpenINT Hub PostgreSQL database from a dump.
#
# Usage:
#   docker/restore.sh INPUT_FILE
#
# INPUT_FILE is a SQL dump (optionally gzipped) produced by docker/backup.sh.
# The API and worker must be stopped before restoring.
#
# Status: STUB. The real restore logic (psql through `docker compose exec
# openint-db`, with a confirmation prompt) comes later.
set -eu

if [ "$#" -ne 1 ]; then
    echo "usage: $0 INPUT_FILE" >&2
    exit 2
fi

echo "not implemented: OpenINT Hub restore from $1" >&2
exit 1
