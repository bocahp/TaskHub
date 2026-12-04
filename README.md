
# TaskHub – Task Management API

TaskHub is a task management backend application built with FastAPI as part of the Python Tech Stack training module.

The application follows a layered architecture and provides workspace-based collaboration, task management, authentication, authorization, searching, filtering, pagination, and Redis caching.

## 1. Tech Stack

| Technology | Purpose |
|---|---|
| Python 3.14 | Programming language |
| FastAPI | Backend API framework |
| Pydantic v2 | Request validation and serialization |
| SQLAlchemy 2.x Async | ORM and database access |
| PostgreSQL | Primary database |
| Alembic | Database migrations |
| Redis 8 | Task list caching |
| redis-py 8.x | Async Redis client |
| Pytest | Automated testing |
| HTTPX | API testing |
| Ruff | Linting and formatting |
| Mypy | Static type checking |
| Docker | Multi-stage application image |
| FastAPI BackgroundTasks | Post-response background email notifications |
| SMTP / smtplib | Task assignment email delivery |
| Mailpit | Local SMTP testing and email inspection |
| Docker Compose | API, PostgreSQL, Redis, Mailpit and migrations |

## 2. Project Structure

```text
FastAPIProject/
│
├── app/
│   ├── constants/
│   ├── core/
│   ├── db/
│   ├── dependencies/
│   ├── domain/
│   ├── models/
│   ├── repositories/
│   ├── routers/
│   ├── schemas/
│   ├── services/
│   └── main.py
│
├── migrations/
│   └── versions/
│
├── tests/
│   ├── test_repositories/
│   ├── test_schemas/
│   ├── test_services/
│   ├── conftest.py
│   ├── test_tasks.py
│   ├── test_openapi.py
│   ├── test_labels.py
│   └── test_task_search.py
│
├── .dockerignore
├── .env.example
├── Dockerfile
├── compose.yaml
├── alembic.ini
├── pyproject.toml
└── README.md
```

## 3. Setup

### 3.1. Create Virtual Environment

```powershell
python -m venv .venv
```

### 3.2. Activate Virtual Environment

```powershell
.\.venv\Scripts\Activate.ps1
```

### 3.3. Install Dependencies

```powershell
python -m pip install -e ".[dev]"
```

### 3.4. Configure Environment Variables

Copy the example environment file:

```powershell
Copy-Item .env.example .env
```

Generate a JWT secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Update `.env` with the generated secret and the appropriate PostgreSQL connection settings.

Important environment variables:

| Variable | Description | Default |
|---|---|---|
| DATABASE_URL | PostgreSQL connection URL | Required |
| TEST_DATABASE_URL | PostgreSQL test database URL | Required for tests |
| DEBUG | Enable debug mode | false |
| JWT_SECRET_KEY | JWT signing secret | Required |
| ACCESS_TOKEN_EXPIRE_MINUTES | Access token lifetime | 15 |
| REFRESH_TOKEN_EXPIRE_DAYS | Refresh token lifetime | 7 |
| REDIS_URL | Redis connection URL | redis://127.0.0.1:6379/0 |
| REDIS_CACHE_TTL_SECONDS | Task cache expiration | 60 |
| REDIS_SOCKET_TIMEOUT_SECONDS | Redis socket timeout | 0.5 |
| SMTP_HOST | SMTP server hostname | 127.0.0.1 |
| SMTP_PORT | SMTP server port | 1025 |
| SMTP_FROM_EMAIL | Notification sender address | notifications@taskhub.local |
| SMTP_USERNAME | Optional SMTP username | None |
| SMTP_PASSWORD | Optional SMTP password | None |
| SMTP_STARTTLS | Enable SMTP STARTTLS | false |
| SMTP_TIMEOUT_SECONDS | SMTP connection timeout | 5.0 |
| POSTGRES_DB | Docker Compose database name | taskhub_compose |
| POSTGRES_USER | Docker Compose database user | taskhub_user |
| POSTGRES_PASSWORD | Docker Compose database password | Required |

Use separate PostgreSQL databases for application data and automated tests.

## 4. Database Setup

Ensure PostgreSQL is running and the databases configured in `.env` are available.

Apply database migrations:

```powershell
alembic upgrade head
```

## 5. Redis Setup

TaskHub uses Redis 8 for caching task list responses.

Create the Redis container for local development:

```powershell
docker run -d `
    --name taskhub-redis `
    --restart unless-stopped `
    -p 127.0.0.1:6379:6379 `
    --health-cmd "redis-cli ping" `
    --health-interval 5s `
    --health-timeout 3s `
    --health-retries 10 `
    redis:8-alpine
```

For an existing container:

```powershell
docker start taskhub-redis
```

Verify Redis:

```powershell
docker exec taskhub-redis redis-cli ping
```

Expected response:

```text
PONG
```

Redis is used as a cache, not as the primary data store. If Redis is unavailable, task list requests fall back to PostgreSQL.


## 6. Docker Compose Deployment

TaskHub supports containerized deployment using Docker Compose.

The Compose stack includes:

| Service | Description |
|---|---|
| api | FastAPI application |
| db | PostgreSQL 16 |
| redis | Redis 8 cache |
| mailpit | Local SMTP testing server |
| migrate | Alembic database migrations |

### 6.1. Configure Environment

Copy the example environment file:

```powershell
Copy-Item .env.example .env
```

Generate a JWT secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Update `.env` with:
- `JWT_SECRET_KEY`
- `POSTGRES_PASSWORD`

### 6.2. Build and Start Services

```powershell
docker compose up -d --build
```

Check service status:

```powershell
docker compose ps
```

The API waits for PostgreSQL and Redis healthchecks and successful database migrations before starting.

### 6.3. Application URLs

| Service | URL |
|---|---|
| API | http://127.0.0.1:8001 |
| Health check | http://127.0.0.1:8001/health |
| Swagger UI | http://127.0.0.1:8001/docs |
| ReDoc | http://127.0.0.1:8001/redoc |
| Mailpit | http://127.0.0.1:8025 |

### 6.4. View Logs

```powershell
docker compose logs -f api
docker compose logs -f db
docker compose logs -f migrate
```

### 6.5. Stop Services

```powershell
docker compose down
```

Docker Compose uses a named PostgreSQL volume to preserve database data. Do not use `docker compose down -v` unless intentionally deleting the database volume.

## 7. Background Email Notifications

TaskHub sends email notifications when a task is assigned to a user.

Notification behavior:
- A new task with an assignee triggers an email.
- Changing the assignee sends an email to the new assignee.
- Keeping the same assignee does not trigger another notification.
- Removing an assignee does not send an email.
- Email delivery runs through FastAPI BackgroundTasks after a successful database commit.

Mailpit is used for local email testing. The API container connects to its SMTP service internally.


## 8. Run Application

Start the FastAPI development server:

```powershell
uvicorn app.main:app --reload
```

Application URL:

```text
http://127.0.0.1:8000
```

API documentation:

- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc

## 9. Task API

| Method | Endpoint | Description |
|---|---|---|
| POST | /api/v1/projects/{project_id}/tasks | Create a task |
| GET | /api/v1/projects/{project_id}/tasks | List, search, filter, sort and paginate tasks |
| GET | /api/v1/tasks/{task_id} | Retrieve a task |
| PATCH | /api/v1/tasks/{task_id} | Update a task |
| DELETE | /api/v1/tasks/{task_id} | Delete a task |

### 9.1. Search

Search task titles and descriptions using case-insensitive matching.

Query parameter:

- `search`

Whitespace is normalized, and SQL wildcard characters are escaped.

### 9.2. Filtering

Supported filters:

| Parameter | Description |
|---|---|
| status | Filter by task status; supports multiple values |
| priority | Filter by task priority; supports multiple values |
| assignee_id | Filter by assigned users; supports multiple values |
| due_date_from | Minimum due date |
| due_date_to | Maximum due date |
| label_id | Filter tasks assigned to a label |

Different filter groups are combined using AND conditions.

### 9.3. Sorting

Supported sort fields:

- `created_at`
- `due_date`
- `priority`
- `title`

Sort direction:

- `asc`
- `desc`

Priority sorting follows the business order:

```text
LOW → MEDIUM → HIGH → URGENT
```

Tasks without due dates are placed last for both ascending and descending due-date sorting.

### 9.4. Pagination

| Parameter | Default | Constraint |
|---|---:|---|
| page | 1 | Minimum 1 |
| limit | 20 | 1–100 |

Pagination response:

```json
{
  "items": [],
  "total": 0,
  "page": 1,
  "limit": 20
}
```

### 9.5. Example Request

```http
GET /api/v1/projects/{project_id}/tasks?search=fastapi&status=TODO&status=IN_PROGRESS&priority=HIGH&sort_by=due_date&sort_order=asc&page=1&limit=10
```

## 10. Redis Cache Design

Task list responses are cached using Redis.

Cache behavior:

- Cache keys are scoped by project and user.
- Search, filters, sorting, and pagination are included in cache identity.
- Cache entries have a configurable TTL.
- Project generation versions are used for cache invalidation.
- Task creation, updates, and deletion invalidate the affected project cache.
- Label assignment, removal, and deletion invalidate affected task list caches.
- Redis connection failures fall back to PostgreSQL.

Authorization is checked before accessing cached task data.

Cache invalidation occurs after successful PostgreSQL commits. Failed transactions do not invalidate the cache.

## 11. Testing

Run the complete test suite:

```powershell
pytest -q
```

Run Ruff:

```powershell
ruff check .
```

Run Mypy:

```powershell
mypy app tests
```

Tests require a configured PostgreSQL test database.

## 12. Development Progress

| Day | Topic | Status |
|---|---|---|
| Day 1 | Core Setup and CRUD | Completed |
| Day 2 | Database, Models and Migrations | Completed |
| Day 3 | Authentication and Authorization | Completed |
| Day 4 | Workspace Management | Completed |
| Day 5 | Task Management | Completed |
| Day 6 | Labels and Comments | Completed |
| Day 7 | Search, Filtering, Pagination and Caching | Completed |
| Day 8 | Background Tasks, Swagger and Docker | Completed |

## 13. Latest Validation

- Pytest: 267 passed.
- Ruff: All checks passed.
- Ruff format: All changed files formatted.
- Mypy: No issues found in 79 source files.
- Docker Compose: API, PostgreSQL, Redis and Mailpit healthy.
- Alembic: Database migrations completed successfully.
- SMTP: Task assignment and reassignment email delivery verified using Mailpit.
- OpenAPI: Metadata, tags, endpoints and OAuth2 authentication tested.
