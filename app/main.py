import logging

from fastapi import FastAPI

from app.api import auth, health, jobs, variants, usage
from app.core.config import settings
from app.core.errors import install_error_handlers
from app.core.limits import UploadSizeLimit

logging.basicConfig(level=logging.INFO)
if settings.jwt_secret == "change-me":
    logging.getLogger("app").warning(
        "JWT_SECRET is the default value: set a long random one in .env"
    )

app = FastAPI(title="Genome Agent API", docs_url="/api/docs", openapi_url="/api/openapi.json")
install_error_handlers(app)
app.add_middleware(UploadSizeLimit, path="/api/jobs")
app.add_middleware(UploadSizeLimit, path="/api/jobs/build-check")
app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(usage.router, prefix="/api")
app.include_router(variants.router, prefix="/api")
