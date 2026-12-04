from app.main import app


def test_openapi_contains_api_metadata_and_tags() -> None:
    schema = app.openapi()

    assert schema["info"]["title"] == "TaskHub API"
    assert schema["info"]["version"] == "0.1.0"
    assert "TaskHub" in schema["info"]["description"]

    expected_tags = {
        "Authentication",
        "Users",
        "Workspaces",
        "Tasks",
        "Labels",
        "Comments",
        "Health",
    }

    actual_tags = {tag["name"] for tag in schema["tags"]}

    assert actual_tags == expected_tags


def test_openapi_contains_expected_api_endpoints() -> None:
    schema = app.openapi()
    paths = schema["paths"]

    assert "/health" in paths
    assert "get" in paths["/health"]

    assert "/api/v1/auth/register" in paths
    assert "post" in paths["/api/v1/auth/register"]

    assert "/api/v1/auth/login" in paths
    assert "post" in paths["/api/v1/auth/login"]

    assert "/api/v1/projects/{project_id}/tasks" in paths
    assert "get" in paths["/api/v1/projects/{project_id}/tasks"]
    assert "post" in paths["/api/v1/projects/{project_id}/tasks"]

    assert "/api/v1/tasks/{task_id}" in paths
    assert "get" in paths["/api/v1/tasks/{task_id}"]
    assert "patch" in paths["/api/v1/tasks/{task_id}"]
    assert "delete" in paths["/api/v1/tasks/{task_id}"]


def test_openapi_uses_oauth2_password_authentication() -> None:
    schema = app.openapi()

    security_schemes = schema["components"]["securitySchemes"]

    oauth2_schemes = [
        (name, definition)
        for name, definition in security_schemes.items()
        if definition["type"] == "oauth2"
    ]

    assert len(oauth2_schemes) == 1

    scheme_name, oauth2_scheme = oauth2_schemes[0]

    password_flow = oauth2_scheme["flows"]["password"]

    assert password_flow["tokenUrl"] == "/api/v1/auth/login"

    # Protected task endpoints must require OAuth2 authentication.
    task_operation = schema["paths"]["/api/v1/tasks/{task_id}"]["patch"]

    assert {scheme_name: []} in task_operation["security"]

    # Login itself must not require an existing access token.
    login_operation = schema["paths"]["/api/v1/auth/login"]["post"]

    assert "security" not in login_operation

    # Public health endpoint must not require authentication.
    health_operation = schema["paths"]["/health"]["get"]

    assert "security" not in health_operation
