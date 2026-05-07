#!/bin/bash
set -e

echo "SERVICE_TYPE='${SERVICE_TYPE}'"
if [ "$SERVICE_TYPE" = "worker_critical" ]; then
    echo "Starting arq critical worker..."
    exec arq app.worker.CriticalWorkerSettings
elif [ "$SERVICE_TYPE" = "worker_default" ]; then
    echo "Starting arq default worker..."
    exec arq app.worker.DefaultWorkerSettings
elif [ "$SERVICE_TYPE" = "worker_low" ]; then
    echo "Starting arq low worker..."
    exec arq app.worker.LowWorkerSettings
elif [ "$SERVICE_TYPE" = "worker" ]; then
    # Legacy alias — routes to critical for ENTERPRISE tenants
    echo "Starting arq critical worker (legacy SERVICE_TYPE=worker)..."
    exec arq app.worker.CriticalWorkerSettings
else
    echo "Running database migrations..."
    alembic upgrade heads
    echo "Starting API server on port ${PORT:-8000}..."
    exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
fi
