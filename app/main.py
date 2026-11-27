from fastapi import FastAPI

from app.api import health

app = FastAPI(title="Genome Agent API", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(health.router, prefix="/api")
