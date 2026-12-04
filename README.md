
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
| Docker | Database and Redis services |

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
│   ├── test_labels.py
│   └── test_task_search.py
│
├── .env.example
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

## 6. Run Application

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

## 7. Task API

| Method | Endpoint | Description |
|---|---|---|
| POST | /api/v1/projects/{project_id}/tasks | Create a task |
| GET | /api/v1/projects/{project_id}/tasks | List, search, filter, sort and paginate tasks |
| GET | /api/v1/tasks/{task_id} | Retrieve a task |
| PATCH | /api/v1/tasks/{task_id} | Update a task |
| DELETE | /api/v1/tasks/{task_id} | Delete a task |

### 7.1. Search

Search task titles and descriptions using case-insensitive matching.

Query parameter:

- `search`

Whitespace is normalized, and SQL wildcard characters are escaped.

### 7.2. Filtering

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

### 7.3. Sorting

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

### 7.4. Pagination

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

### 7.5. Example Request

```http
GET /api/v1/projects/{project_id}/tasks?search=fastapi&status=TODO&status=IN_PROGRESS&priority=HIGH&sort_by=due_date&sort_order=asc&page=1&limit=10
```

## 8. Redis Cache Design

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

## 9. Testing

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

## 10. Development Progress

| Day | Topic | Status |
|---|---|---|
| Day 1 | Core Setup and CRUD | Completed |
| Day 2 | Database, Models and Migrations | Completed |
| Day 3 | Authentication and Authorization | Completed |
| Day 4 | Workspace Management | Completed |
| Day 5 | Task Management | Completed |
| Day 6 | Labels and Comments | Completed |
| Day 7 | Search, Filtering, Pagination and Caching | Implemented |
| Day 8 | Background Tasks, Swagger and Docker | Pending |

## 11. Latest Validation

Latest full regression test results:

- Pytest: 262 passed.
- Ruff Check: All checks passed.
- Mypy: No issues found in 105 source files.
