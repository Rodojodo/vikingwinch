# 🗃️ Viking Winch (EAGLE)

> A digital solution to modernize physical winch logkeeping.

Viking Winch is a comprehensive full-stack application designed to replace traditional paper-based winch logs. Built for reliability and ease of use, it streamlines the recording of launch data, providing real-time insights and a durable digital trail for soaring and gliding operations.

## 🏗️ Architecture & Tech Stack

Viking Winch is built with a modern, robust technology stack designed for performance and maintainability:

- **Frontend**: React, TypeScript, and Vite for a lightning-fast, responsive user interface. ⚛️
- **Backend**: FastAPI (Python) for a high-performance, asynchronous REST API. ⚡
- **Database**: MySQL, accessed through async SQLAlchemy (asyncmy) with Alembic for reliable data persistence and schema migrations. 🗄️
- **Infrastructure**: Docker Compose for the MySQL database and a containerized backend (`backend/Dockerfile`, also used for the Railway deployment). 🐳

## 📋 Prerequisites

Ensure your development environment meets the following requirements:

- **Python**: `>=3.11` (the Docker image uses 3.11, CI uses 3.12) 🐍
- **Node.js**: 22.22+ or 24.15+ (needed by jsdom 30 for the tests; Vite 8 alone needs 20.19+; CI uses 22) 🟢
- **Docker**: Installed and running (along with Docker Compose) 📦
- **uv**: Fast Python package installer and resolver (`curl -LsSf https://astral.sh/uv/install.sh | sh`) 🚀

## 🚀 Quick Start

We provide convenience scripts to start and stop the entire stack effortlessly.

### Using Fish Shell 🐟

```fish
./start.fish
./stop.fish
```

### Using Bash Shell 🐚

```bash
./start.sh
./stop.sh
```

## 🛠️ Manual Setup & Configuration

If you prefer to run the components manually, follow these instructions.

### 1. Environment Configuration ⚙️

Both the frontend and backend require environment variables to function correctly.

**Frontend Configuration:**
Copy the template and set the Clerk publishable key (Clerk is the default provider).
```bash
cd vikingwinch-frontend
cp .env.example .env
```
Ensure `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` is set. `VITE_AZURE_CLIENT_ID`, `VITE_AZURE_TENANT_ID` and `VITE_API_SCOPE` are only needed when `VITE_AUTH_PROVIDER="msal"`.

**Backend and Database Configuration:**
Copy the template to a `.env` file in the repository root. Docker Compose and the backend both read it:
```bash
cp .env.example .env
```
Fill in the `CLERK_*` values; the database values work as they are for local development. See [docs/authentication.md](docs/authentication.md) for the full list of authentication settings.

### 2. Database Initialization 🗄️

Ensure the Docker daemon is running, then spin up the MySQL container:
```bash
sudo systemctl enable --now docker
docker compose up -d db
```
(`docker compose up -d` without `db` also starts the containerized backend on port 8000, which clashes with the local API server below.)

### 3. Backend Setup 🐍

Initialize the database schema and start the API server:
```bash
cd backend
# Apply latest schema migrations
uv run alembic upgrade head

# Optional: Seed the database with mock data
# docker exec -i vgs_mysql_mock mysql -u vgs_api -plocaldev_api vgs_management < database/seed.sql

# Start the API server
uv run uvicorn main:app
```
*(If you encounter a `503 Service Unavailable` error, the database is still initializing. Wait 10 seconds and try again.)*

The interactive API documentation will be available at: **[http://127.0.0.1:8000/docs#/](http://127.0.0.1:8000/docs#/)**

#### Managing Database Migrations
When modifying SQLAlchemy models, generate and apply new migrations using Alembic:
```bash
cd backend
uv run alembic revision --autogenerate -m "Description of changes"
uv run alembic upgrade head
```

### 4. Frontend Setup 💻

In a new terminal window, install dependencies and start the Vite development server:
```bash
cd vikingwinch-frontend
npm install
npm run dev
```

The application will be accessible at the local URL provided by Vite (typically `http://localhost:5173`).
