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


def finished_job(job: OwnedJob, response: Response) -> dict:
    """A dependency, so errors and headers are ready before the event stream starts."""
    if job["state"] != "done":
        raise ApiError(404, "NOT_FOUND", "The analysis of this job is not finished yet")
    # Without this the Next.js proxy may gzip the stream and hold the events back.
    response.headers["Cache-Control"] = "no-transform"
    return job


def _save(db: psycopg.Connection, job: dict, question: str, reply: ChatReply) -> None:
    """Both messages in one statement: a question is never stored without its reply."""
    source_ids = list(dict.fromkeys(sid for s in reply.sentences for sid in s.source_ids))
    db.execute(
        "INSERT INTO chat_messages (job_id, user_id, role, content, source_ids) "
        "VALUES (%s, %s, 'user', %s, NULL), (%s, %s, 'assistant', %s, %s)",
        # The reply is stored as JSON, so every sentence keeps its own source IDs.
        (job["id"], job["user_id"], question,
         job["id"], job["user_id"], reply.model_dump_json(), Jsonb(source_ids)),
    )


@router.post(
    "",
    response_class=EventSourceResponse,
    response_model_exclude_none=True,
    responses={401: _ERROR, 403: _ERROR, 404: _ERROR},
)
async def ask(
    job: Annotated[dict, Depends(finished_job)],
    db: Database,
    body: ChatQuestion,
) -> AsyncIterator[ChatEvent]:
    """Ask a question. Server-sent events, the format is described at `stream_answer`.

    The question and the reply are saved just before "done" is sent. If that fails, an extra
    "error" event says so.
    """
    tools = ChatTools(db, job["id"], job["user_id"])
    async with aclosing(stream_answer(JobStore(), tools, body.question)) as events:
        async for event in events:
            if event.reply:
                try:
                    await asyncio.to_thread(_save, db, job, body.question, event.reply)
                except psycopg.Error as exc:  # for example, the job was deleted meanwhile
                    log.error("job %s chat not saved: %s", job["id"], type(exc).__name__)
                    yield ChatEvent(type="error", message=NOT_SAVED)
            yield event


@router.get("", response_model=ChatHistory, responses={401: _ERROR, 403: _ERROR, 404: _ERROR})
def get_history(job: OwnedJob, db: Database):
    """All questions and verified replies of the job, oldest first."""
    rows = db.execute(
        # A question and its reply share one created_at; "user" sorts after "assistant".
        "SELECT id, role, content, created_at FROM chat_messages WHERE job_id = %s "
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
