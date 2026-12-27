# Shared image for the api and worker containers.
FROM python:3.12-slim

# WeasyPrint (PDF report) needs Pango and at least one font at runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 fonts-dejavu-core && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /srv
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

COPY . .
ENV PATH="/srv/.venv/bin:$PATH" PYTHONPATH=/srv

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
