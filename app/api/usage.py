import logging

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CurrentUser, Database
from app.core.errors import ApiError, ErrorResponse
from llm.client import LLMError, daily_usage

log = logging.getLogger(__name__)
router = APIRouter(prefix="/usage", tags=["usage"])


class ProviderUsageOut(BaseModel):
    provider: str
    requests: int
    tokens: int
    daily_requests: int | None  # the configured limit; null = no limit set
    daily_tokens: int | None


class UsageTodayOut(BaseModel):
    providers: list[ProviderUsageOut]


@router.get(
    "/today",
    response_model=UsageTodayOut,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def usage_today(user: CurrentUser, db: Database) -> dict:
    """Free LLM quota used today (UTC), shared by all users, in provider order."""
    try:
        return {"providers": daily_usage(db)}
    except LLMError as exc:
        # Bad LLM_* settings are an operator problem: log the detail, keep it out of the response.
        log.error("LLM provider settings are invalid: %s", exc)
        raise ApiError(503, "LLM_CONFIG_INVALID", "AI provider settings are invalid.") from exc
