import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import auth, chat, health, jobs, tools, usage, variants
from app.core.config import settings
from app.core.errors import install_error_handlers
from app.core.limits import (
    MAX_QUESTION_BYTES,
    SLACK,
    BodySizeLimit,
    fasta_too_large,
    question_too_large,
)
from bio.fasta import MAX_FILE_BYTES

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.check_jwt_secret()  # an error here stops the server before it takes requests
    yield


app = FastAPI(
    title="Genome Agent API", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan,
)
install_error_handlers(app)
app.add_middleware(BodySizeLimit, path="/api/jobs(/build-check)?")
app.add_middleware(
    BodySizeLimit,
    path="/api/jobs/[^/]+/chat",
    limit=MAX_QUESTION_BYTES,
    error=question_too_large,
)
app.add_middleware(
    BodySizeLimit,
    path="/api/tools/fasta-compare",
    limit=2 * MAX_FILE_BYTES + SLACK,
    error=fasta_too_large,
)
for module in (health, auth, jobs, usage, variants, chat, tools):
    app.include_router(module.router, prefix="/api")

_default_openapi = app.openapi


_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def _openapi() -> dict:
    # FastAPI documents 422 as HTTPValidationError on routes that take input; our handler
    # answers with ErrorResponse, so point those 422s at it (routes without input get none).
    if app.openapi_schema:
        return app.openapi_schema
    schema = _default_openapi()
    schemas = schema["components"]["schemas"]
    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)
    ref = {"$ref": "#/components/schemas/ErrorResponse"}
    for path in schema["paths"].values():
        for method, operation in path.items():
            if method in _METHODS and "422" in operation.get("responses", {}):
                operation["responses"]["422"]["content"] = {"application/json": {"schema": ref}}
    app.openapi_schema = schema
    return schema


app.openapi = _openapi
