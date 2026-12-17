import logging

from fastapi import FastAPI

from app.api import auth, health, jobs, usage, variants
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
for module in (health, auth, jobs, usage, variants):
    app.include_router(module.router, prefix="/api")

_default_openapi = app.openapi


def _openapi() -> dict:
    # FastAPI documents 422 as HTTPValidationError on routes that take input; our handler
    # answers with ErrorResponse, so point those 422s at it (routes without input get none).
    schema = _default_openapi()
    schemas = schema["components"]["schemas"]
    if schemas.pop("HTTPValidationError", None) is not None:
        schemas.pop("ValidationError", None)
        ref = {"$ref": "#/components/schemas/ErrorResponse"}
        for operation in (op for path in schema["paths"].values() for op in path.values()):
            if "422" in operation.get("responses", {}):
                operation["responses"]["422"]["content"] = {"application/json": {"schema": ref}}
    return schema


app.openapi = _openapi
