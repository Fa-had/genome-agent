import logging

from fastapi import FastAPI

from app.api import auth, health, jobs, usage, variants
from app.core.config import settings
from app.core.errors import ErrorResponse, install_error_handlers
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
# Documents our 422 shape in OpenAPI instead of FastAPI's HTTPValidationError.
_VALIDATION = {422: {"model": ErrorResponse}}
for module in (health, auth, jobs, usage, variants):
    app.include_router(module.router, prefix="/api", responses=_VALIDATION)
