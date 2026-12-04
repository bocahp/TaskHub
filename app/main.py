from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.exceptions import AppException
from app.db.redis import create_redis_client
from app.db.session import engine
from app.routers.auth import router as auth_router
from app.routers.comments import router as comments_router
from app.routers.database import router as database_router
from app.routers.health import router as health_router
from app.routers.labels import router as labels_router
from app.routers.tasks import router as tasks_router
from app.routers.users import router as users_router
from app.routers.workspaces import router as workspaces_router


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    redis_client = create_redis_client()
    application.state.redis = redis_client

    try:
        yield
    finally:
        try:
            await redis_client.aclose()
        finally:
            await engine.dispose()


app = FastAPI(
    title="TaskHub API",
    summary="Workspace-based task management API",
    description=(
        "# TaskHub API\n\n"
        "TaskHub is a task management system built with FastAPI. "
        "It supports workspace-based collaboration, project task "
        "management, labels, comments, authentication, and authorization.\n\n"
        "## Authentication\n\n"
        "Protected endpoints use OAuth2 Password Bearer authentication. "
        "Use the `/api/v1/auth/login` endpoint to obtain an access token. "
        "Enter your account email in the Swagger Authorize Username field.\n\n"
        "## API documentation\n\n"
        "Use the endpoints below to manage users, workspaces, projects, "
        "tasks, labels, and comments."
    ),
    version="0.1.0",
    openapi_tags=[
        {
            "name": "Authentication",
            "description": ("User registration, login, token refresh, and logout."),
        },
        {
            "name": "Users",
            "description": "User account and profile operations.",
        },
        {
            "name": "Workspaces",
            "description": ("Workspace management and workspace member operations."),
        },
        {
            "name": "Tasks",
            "description": (
                "Create, assign, update, delete, search, filter, "
                "and paginate project tasks."
            ),
        },
        {
            "name": "Labels",
            "description": (
                "Manage project labels and assign or remove labels from tasks."
            ),
        },
        {
            "name": "Comments",
            "description": ("Create and manage comments associated with tasks."),
        },
        {
            "name": "Health",
            "description": ("Application health and database connectivity checks."),
        },
    ],
    lifespan=lifespan,
)

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(workspaces_router)
app.include_router(tasks_router)
app.include_router(database_router)
app.include_router(labels_router)
app.include_router(comments_router)


@app.exception_handler(AppException)
async def handle_app_exception(
    request: Request,
    exc: AppException,
) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None

    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.message},
        headers=headers,
    )
