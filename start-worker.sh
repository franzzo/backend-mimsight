#!/bin/bash
set -e

echo "Starting arq worker..."
exec arq app.worker.WorkerSettings
