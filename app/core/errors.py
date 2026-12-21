"""One error shape for the whole API: {"error": {"code", "message", "line"}}.

Codes: NOT_AUTHENTICATED 401, INVALID_CREDENTIALS 401, NOT_OWNER 403, NOT_FOUND 404,
EMAIL_TAKEN 409, JOB_RUNNING 409, FILE_TOO_LARGE 413, INVALID_VCF 400 (with line),
CONFIRMATION_REQUIRED 400, INVALID_INPUT 400, UNSUPPORTED_BUILD 400, RATE_LIMITED 429 (X-05),
VALIDATION_ERROR 422.
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ErrorBody(BaseModel):
    code: str
    message: str
    line: int | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class ApiError(HTTPException):
    # Subclasses HTTPException on purpose: FastAPI passes HTTPException through even when it is
    # raised while the request body is being read (the upload size limit does that).
    def __init__(self, status_code: int, code: str, message: str, line: int | None = None):
        super().__init__(status_code=status_code, detail=message)
        self.code, self.message, self.line = code, message, line


def error_response(
    status_code: int, code: str, message: str, line: int | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code, content={"error": {"code": code, "message": message, "line": line}}
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.line)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Name only the first bad field: FastAPI's default body echoes the input and pydantic
        # internals.
        errors = exc.errors()
        first = errors[0] if errors else {}
        field = ".".join(str(p) for p in first.get("loc", ()))
        if first.get("type") == "json_invalid":  # loc is a character offset, not a field
            message = "Invalid JSON body"
        else:
            message = f"Invalid value for {field}" if field else "Invalid request"
        return error_response(422, "VALIDATION_ERROR", message)
