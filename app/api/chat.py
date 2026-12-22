"""Chat about a finished job (T-30): ask a question as an event stream, and read the history."""

import asyncio
import datetime as dt
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, Response
from fastapi.sse import EventSourceResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, StringConstraints

from agents.chat_agent import MAX_QUESTION, ChatEvent, ChatReply, ChatTools, stream_answer
from app.api.deps import Database, OwnedJob
from app.api.variants import ResearchResult
from app.core.errors import ApiError
from app.core.limits import check_chat_limit, end_question
from worker.store import JobStore

log = logging.getLogger("chat")
router = APIRouter(prefix="/jobs/{job_id}/chat", tags=["chat"])

# Written out because FastAPI would document a `model` here as an event stream, not as JSON.
_ERROR = {
    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}}
}
NOT_SAVED = "This answer could not be saved in the chat history."


class ChatQuestion(BaseModel):
    # Postgres cannot store a NUL character.
    question: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=MAX_QUESTION, pattern=r"^[^\x00]*$"
        ),
    ]


class ChatMessage(BaseModel):
    id: uuid.UUID
    role: Literal["user", "assistant"]
    question: str | None = None  # only for role "user"
    reply: ChatReply | None = None  # only for role "assistant"
    created_at: dt.datetime


class ChatHistory(ResearchResult):
    items: list[ChatMessage]


def finished_job(job: OwnedJob) -> dict:
    if job["state"] != "done":
        raise ApiError(404, "NOT_FOUND", "The analysis of this job is not finished yet")
    return job


def start_question(
    job: Annotated[dict, Depends(finished_job)],
    db: Database,
    body: ChatQuestion,
    response: Response,
) -> dict:
    """Save the question before it is answered, so it counts even if the page is closed.

    A dependency, so errors and headers are ready before the event stream starts.
    """
    # Without this the Next.js proxy may gzip the stream and hold the events back.
    response.headers["Cache-Control"] = "no-transform"
    check_chat_limit(db, job["user_id"])
    question = db.execute(
        "INSERT INTO chat_messages (job_id, user_id, role, content) "
        "SELECT id, user_id, 'user', %s FROM jobs WHERE id = %s "
        "FOR KEY SHARE RETURNING job_id, user_id, content, created_at",
        (body.question, job["id"]),
    ).fetchone()
    if question is None:  # deleted a moment ago
        raise ApiError(404, "NOT_FOUND", "Job not found")
    return question


def _save_reply(db: psycopg.Connection, question: dict, reply: ChatReply) -> None:
    """Save it and let the user ask again; both before "done", or the next question gets a 429."""
    source_ids = list(dict.fromkeys(sid for s in reply.sentences for sid in s.source_ids))
    try:
        db.execute(
            "INSERT INTO chat_messages (job_id, user_id, role, content, source_ids, created_at) "
            "VALUES (%s, %s, 'assistant', %s, %s, %s)",
            # The reply is stored as JSON, so every sentence keeps its own source IDs. The time is
            # the question's: that is what makes the two a pair, see get_history.
            (question["job_id"], question["user_id"], reply.model_dump_json(), Jsonb(source_ids),
             question["created_at"]),
        )
    finally:
        end_question(db, question["user_id"])


@router.post(
    "",
    response_class=EventSourceResponse,
    response_model_exclude_none=True,
    responses={401: _ERROR, 403: _ERROR, 404: _ERROR, 429: _ERROR},
)
async def ask(
    question: Annotated[dict, Depends(start_question)], db: Database
) -> AsyncIterator[ChatEvent]:
    """Ask a question. Server-sent events, the format is described at `stream_answer`.

    The reply is saved just before "done" is sent. If that fails, an extra "error" event says so.
    """
    job_id = question["job_id"]
    tools = ChatTools(db, job_id, question["user_id"])
    async with aclosing(stream_answer(JobStore(), tools, question["content"])) as events:
        async for event in events:
            if event.reply:
                try:
                    await asyncio.to_thread(_save_reply, db, question, event.reply)
                except psycopg.Error as exc:  # for example, the job was deleted meanwhile
                    log.error("job %s chat not saved: %s", job_id, type(exc).__name__)
                    yield ChatEvent(type="error", reason="not_saved", message=NOT_SAVED)
            yield event


@router.get("", response_model=ChatHistory, responses={401: _ERROR, 403: _ERROR, 404: _ERROR})
def get_history(job: OwnedJob, db: Database):
    """The answered questions of the job with their verified replies, oldest first."""
    rows = db.execute(
        # A question and its reply share one created_at; "user" sorts after "assistant". A
        # question without a reply is still being answered, or the page was closed: not shown.
        "SELECT id, role, content, created_at FROM chat_messages m WHERE job_id = %s "
        "AND EXISTS (SELECT 1 FROM chat_messages r WHERE r.job_id = m.job_id "
        "AND r.created_at = m.created_at AND r.role = 'assistant') "
        "ORDER BY created_at, role DESC",
        (job["id"],),
    ).fetchall()
    items = []
    for row in rows:
        content = row.pop("content")
        if row["role"] == "user":
            items.append(ChatMessage(**row, question=content))
        else:
            items.append(ChatMessage(**row, reply=ChatReply.model_validate_json(content)))
    return ChatHistory(items=items)
