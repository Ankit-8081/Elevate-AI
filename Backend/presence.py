"""Online status, privacy switches and the state of one chat."""
import time

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel

from auth import security, verify_token
from db import get_db

router = APIRouter()
ONLINE_SECONDS = 70  # the app pings every 30s


class Privacy(BaseModel):
    show_online: bool
    read_receipts: bool


def _run(query, params, fetch=True):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(query, params)
    row = cursor.fetchone() if fetch else None
    conn.commit()
    conn.close()
    return row


@router.post("/presence")
def ping(credentials: HTTPAuthorizationCredentials = Depends(security)):
    _run("UPDATE users SET last_seen=%s WHERE email=%s",
         (time.time(), verify_token(credentials.credentials)), fetch=False)
    return {"ok": True}


@router.get("/settings/privacy")
def get_privacy(credentials: HTTPAuthorizationCredentials = Depends(security)):
    row = _run("SELECT show_online, read_receipts FROM users WHERE email=%s",
               (verify_token(credentials.credentials),))
    return {key: bool(value) for key, value in row.items()}


@router.put("/settings/privacy")
def set_privacy(data: Privacy, credentials: HTTPAuthorizationCredentials = Depends(security)):
    _run("UPDATE users SET show_online=%s, read_receipts=%s WHERE email=%s",
         (int(data.show_online), int(data.read_receipts), verify_token(credentials.credentials)), fetch=False)
    return data


@router.get("/messages/status/{user_id}")
def chat_status(user_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    me = _run("SELECT id, show_online FROM users WHERE email=%s", (verify_token(credentials.credentials),))
    other = _run("SELECT show_online, last_seen FROM users WHERE id=%s", (user_id,))
    link = _run(
        """SELECT id, sender_id, status FROM friend_requests
           WHERE ((sender_id=%s AND receiver_id=%s) OR (sender_id=%s AND receiver_id=%s))
           AND status IN ('pending', 'accepted') ORDER BY status LIMIT 1""",
        (me["id"], user_id, user_id, me["id"]),
    )
    is_friend = bool(link) and link["status"] == "accepted"
    request = "none"
    if link and not is_friend:
        request = "sent" if link["sender_id"] == me["id"] else "received"
    # friends only, and only if neither side has hidden it
    online = bool(
        is_friend and other and me["show_online"] and other["show_online"]
        and other["last_seen"] and time.time() - other["last_seen"] < ONLINE_SECONDS
    )
    return {"user_id": user_id, "is_friend": is_friend, "online": online,
            "request": request, "request_id": link["id"] if link else None}
