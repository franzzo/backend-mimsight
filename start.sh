#!/bin/bash
set -e

# Diagnose DATABASE_URL resolution
if [ -z "$DATABASE_URL" ]; then
  echo "WARNING: DATABASE_URL is empty or unset — will fall back to localhost:5432"
else
  echo "DATABASE_URL prefix: ${DATABASE_URL:0:30}..."
fi

echo "Running database migrations..."
alembic upgrade heads

echo "Starting API server on port ${PORT:-8000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
