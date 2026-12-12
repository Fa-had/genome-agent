from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import CurrentUser, Database
from app.core.errors import ErrorResponse
from llm.client import daily_usage

router = APIRouter(prefix="/usage", tags=["usage"])


class ProviderUsageOut(BaseModel):
    provider: str
    requests: int
    tokens: int
    daily_requests: int | None  # the configured limit; null = no limit set
    daily_tokens: int | None


class UsageTodayOut(BaseModel):
    providers: list[ProviderUsageOut]


@router.get("/today", response_model=UsageTodayOut, responses={401: {"model": ErrorResponse}})
def usage_today(user: CurrentUser, db: Database) -> dict:
    """Free LLM quota used today (UTC), shared by all users, in provider order."""
    return {"providers": daily_usage(db)}
