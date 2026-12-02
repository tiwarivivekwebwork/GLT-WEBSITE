"""The signed-in person's own notices (assignment and progress updates)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import db as database
from ..security import current_user
from ..services.notifications import public

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("")
def mine(user: dict = Depends(current_user)):
    rows = list(database.notifications.find({"user_id": user["_id"]}).sort("created_at", -1).limit(30))
    return {"notifications": [public(n) for n in rows], "unread": database.notifications.count_documents({"user_id": user["_id"], "read": False})}


class ReadBody(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=100)   # empty = mark everything read


@router.post("/read")
def mark_read(body: ReadBody, user: dict = Depends(current_user)):
    q: dict = {"user_id": user["_id"], "read": False}
    if body.ids:
        q["_id"] = {"$in": [database.oid(i) for i in body.ids]}
    database.notifications.update_many(q, {"$set": {"read": True}})
    return {"unread": database.notifications.count_documents({"user_id": user["_id"], "read": False})}
