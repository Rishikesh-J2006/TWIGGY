import asyncio
import copy
import json
import secrets

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlmodel import Session

from app import genie
from app.auth import bearer, get_current_user, utcnow
from app.db import engine
from app.genie_models import Conversation
from app.models import User

router = APIRouter()

_locks: dict[str, asyncio.Lock] = {}
_tasks: set = set()


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=64)


def genie_session() -> Session:
    return Session(engine)


async def _run(user_id: int, token: str, message: str, conversation_id: str | None, emit):
    cid = conversation_id or "c_" + secrets.token_urlsafe(9)
    async with _locks.setdefault(cid, asyncio.Lock()):
        with genie_session() as s:
            conv = s.get(Conversation, cid)
            if conv is not None and conv.user_id != user_id:
                conv, cid = None, "c_" + secrets.token_urlsafe(9)  # never touch someone else's chat
            history = list(conv.contents) if conv else []
            state = copy.deepcopy(conv.state) if conv else {"turn": 0, "preview": None}
        await emit("conversation", {"conversation_id": cid})

        async with genie.make_tools(token) as tools:
            await genie.run_turn(history, state, message, genie.make_llm(), tools, emit)

        with genie_session() as s:
            conv = s.get(Conversation, cid) or Conversation(id=cid, user_id=user_id, updated_at=utcnow())
            conv.contents = list(history)
            conv.state = state
            conv.updated_at = utcnow()
            s.add(conv)
            s.commit()


async def _stream(user_id: int, token: str, message: str, conversation_id: str | None):
    queue: asyncio.Queue = asyncio.Queue()

    async def emit(event: str, data: dict):
        await queue.put((event, data))

    async def worker():
        try:
            await _run(user_id, token, message, conversation_id, emit)
        except Exception:
            genie.log.exception("genie request failed")
            await emit("error", {"message": "Genie could not start. Please try again."})
        finally:
            await queue.put(None)

    task = asyncio.create_task(worker())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)

    while True:
        item = await queue.get()
        if item is None:
            break
        event, data = item
        yield f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("/api/genie/chat")
async def chat(body: ChatIn, user: User = Depends(get_current_user), creds=Depends(bearer)):
    return StreamingResponse(
        _stream(user.id, creds.credentials, body.message, body.conversation_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})