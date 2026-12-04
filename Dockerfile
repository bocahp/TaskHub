# ==========================================
# Stage 1: Build dependencies and wheel files
# ==========================================
FROM python:3.14-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

COPY pyproject.toml README.md ./
COPY app ./app

RUN python -m pip wheel \
    --no-cache-dir \
    --wheel-dir=/wheels \
    .


# ==========================================
# Stage 2: Production runtime
# ==========================================
FROM python:3.14-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install CA certificates and create a non-root user.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system taskhub \
    && useradd --system --gid taskhub --create-home taskhub

# Install prebuilt wheels from the builder stage.
COPY --from=builder /wheels /wheels

RUN python -m pip install \
    --no-cache-dir \
    --no-index \
    --find-links=/wheels \
    /wheels/*.whl \
    && rm -rf /wheels

# Copy application and Alembic migration files.
COPY --chown=taskhub:taskhub app ./app
COPY --chown=taskhub:taskhub migrations ./migrations
COPY --chown=taskhub:taskhub alembic.ini ./

USER taskhub

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]