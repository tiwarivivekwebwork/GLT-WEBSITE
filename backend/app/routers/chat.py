from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..services.chatbot import answer

router = APIRouter(prefix="/api/chat", tags=["chat"])

MAX_MESSAGE_LENGTH = 2000
MAX_HISTORY_TURNS = 12


class Turn(BaseModel):
    role: str
    text: str


class ChatBody(BaseModel):
    message: str
    history: list[Turn] = []


# Public on purpose: powers the homepage assistant for visitors without an account.
@router.post("")
def chat(body: ChatBody):
    message = body.message.strip()
    if not message:
        raise HTTPException(400, "message is required")
    if len(message) > MAX_MESSAGE_LENGTH:
        raise HTTPException(400, f"message must be {MAX_MESSAGE_LENGTH} characters or fewer")
    history = [t.model_dump() for t in body.history if t.role in ("user", "assistant")][-MAX_HISTORY_TURNS:]
    return answer(message, history)
