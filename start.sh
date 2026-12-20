#!/usr/bin/env bash

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MAX_WAIT=30
WAITED=0

cd "$REPO_ROOT" || exit 1

# Only MySQL runs in Docker: the API runs locally under uvicorn below, so the
# backend container must not hold port 8000.
echo "Starting database container..."
docker compose stop backend 2>/dev/null
docker compose up -d --remove-orphans db

echo "Waiting for MySQL to accept connections..."
while [ $WAITED -lt $MAX_WAIT ]; do
    if docker exec vgs_mysql_mock mysqladmin ping -h 127.0.0.1 --silent 2>/dev/null; then
        echo "MySQL is ready."
        break
    fi
    sleep 1
    WAITED=$((WAITED + 1))
done

if [ $WAITED -ge $MAX_WAIT ]; then
    echo "MySQL did not become ready within $MAX_WAIT seconds — check 'docker logs vgs_mysql_mock'."
    exit 1
fi

cd backend || exit 1
echo "Applying migrations..."
uv run alembic upgrade head
cd ..

echo "Starting Backend API in the background..."
cd backend || exit 1
uv run uvicorn main:app &
BACKEND_PID=$!
# Stop the API when this script exits (including Ctrl+C), so it does not keep
# holding port 8000. This must be set before the foreground Vite server starts.
trap 'kill $BACKEND_PID 2>/dev/null' EXIT
cd ..

echo "Backend ready at http://localhost:8000/docs"
echo "Starting Vite dev server (foreground)..."
cd vikingwinch-frontend || exit 1
npm run dev
