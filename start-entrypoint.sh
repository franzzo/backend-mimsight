#!/bin/bash
set -e

echo "SERVICE_TYPE='${SERVICE_TYPE}'"
if [ "$SERVICE_TYPE" = "worker" ]; then
    echo "Starting arq worker..."
    exec arq app.worker.WorkerSettings
else
    echo "Running database migrations..."
    alembic upgrade heads
    echo "Starting API server on port ${PORT:-8000}..."
    exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
fi
