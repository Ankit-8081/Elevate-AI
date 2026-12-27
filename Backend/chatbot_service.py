from chatbot import PersistentChatbot
from db import get_db
import json
import os
from uuid import uuid4
from dotenv import load_dotenv

load_dotenv()

bot = PersistentChatbot()
def ask_bot(user_email: str, message: str, history: list):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute(
        'SELECT username, market_readiness, skills FROM users WHERE email = %s',
        (user_email,)
    )
    user = cursor.fetchone()
    conn.close()

    if user:
        name = user["username"]
        readiness = user["market_readiness"]
        skills = json.loads(user["skills"]) if user["skills"] else []
    else:
        name, readiness, skills = "User", "Unknown", []

    user_context = f"Name: {name}, Readiness: {readiness}, Skills: {', '.join(skills)}"

    # memory comes from the saved chat, so it survives restarts and chats don't mix
    key = f"{user_email}:{uuid4()}"
    past = bot._get_session_history(key)
    for row in history:
        (past.add_user_message if row["role"] == "user" else past.add_ai_message)(row["message"])
    try:
        return bot.ask(query=message, session_id=key, user_context=user_context)
    finally:
        bot._store.pop(key, None)
