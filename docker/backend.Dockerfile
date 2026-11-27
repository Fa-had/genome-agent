# Shared image for the api and worker containers.
# WeasyPrint system libs (pango) are added in T-27.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /srv
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

COPY . .
ENV PATH="/srv/.venv/bin:$PATH" PYTHONPATH=/srv

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
