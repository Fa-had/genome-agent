"""Stop oversized uploads while the body is still arriving (FR-01).

Without this, the server would first copy a multi-gigabyte upload to disk and only then
notice it is too big. The exact 50 MB check on the file itself is in app/api/jobs.py.
"""

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings
from app.core.errors import ApiError, error_response

SLACK = 1024 * 1024  # room for the multipart envelope and the small form fields


def too_large() -> ApiError:
    return ApiError(413, "FILE_TOO_LARGE", f"The file is larger than {settings.max_upload_mb:g} MB")


class UploadSizeLimit:
    def __init__(self, app: ASGIApp, path: str = "/api/jobs"):
        self.app, self.path = app, path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != self.path:
            return await self.app(scope, receive, send)

        limit = settings.max_upload_bytes + SLACK
        declared = dict(scope["headers"]).get(b"content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            exc = too_large()
            return await error_response(exc.status_code, exc.code, exc.message)(
                scope, receive, send
            )

        received = 0

        async def counting_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:  # no Content-Length, or a lying one
                    raise too_large()
            return message

        await self.app(scope, counting_receive, send)
