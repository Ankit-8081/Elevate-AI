"""Runs users' code on OnlineCompiler.io's sandbox. Never execute it on this server."""
import os

import requests
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from auth import rate_limit, security, verify_token
from interview_ai import INTERVIEW_SESSIONS

router = APIRouter()
API_URL = "https://api.onlinecompiler.io/api/run-code-sync/"
COMPILERS = {
    "python": "python-3.14", "javascript": "nodejs-24", "typescript": "typescript-deno",
    "c": "gcc-15", "cpp": "g++-15", "java": "openjdk-25", "csharp": "dotnet-csharp-10",
    "go": "go-1.26", "rust": "rust-1.93", "kotlin": "kotlin-2.4", "swift": "swift-6.4",
    "php": "php-8.5", "ruby": "ruby-4.0", "sql": "sqlite-3",
}


class CodeRun(BaseModel):
    language: str
    code: str = Field(min_length=1, max_length=20000)
    input: str = Field(default="", max_length=10000)
    session_id: str = Field(default="", max_length=64)  # set when run from an interview


DAY = 86400


def check_limits(user, session_id):
    """Interviews have their own pool, so using up the Code Editor never blocks an interview."""
    # 2500 editor + 500 interview runs a day keeps within the free 100,000 a month
    if not session_id:
        rate_limit(("editor", user), 30)
        rate_limit(("editor-day", user), 200, DAY, "You've used today's Code Editor runs. Try again tomorrow.")
        rate_limit("editor-everyone", 2500, DAY, "The Code Editor has no runs left today. Try again tomorrow.")
        return
    session = INTERVIEW_SESSIONS.get(session_id)
    if not session or session["user"] != user or session.get("done"):
        raise HTTPException(status_code=403, detail="This interview has ended. Use the Code Editor page to run code.")
    rate_limit(("interview", user), 30)
    rate_limit(("interview-session", session_id), 30, DAY, "No runs left in this interview. You can still submit your code.")
    rate_limit(("interview-day", user), 90, DAY, "You've used today's interview runs. You can still submit your code.")
    rate_limit("interview-everyone", 500, DAY, "No interview runs left today. You can still submit your code.")


@router.post("/code/run")
def run_code(data: CodeRun, credentials: HTTPAuthorizationCredentials = Depends(security)):
    user = verify_token(credentials.credentials)
    key = os.getenv("ONLINECOMPILER_API_KEY")
    if not key:
        raise HTTPException(status_code=503, detail="The code runner is not set up yet.")
    if data.language not in COMPILERS:
        raise HTTPException(status_code=400, detail="Unsupported language")
    check_limits(user, data.session_id)
    try:
        res = requests.post(
            API_URL,
            headers={"Authorization": key},
            json={"compiler": COMPILERS[data.language], "code": data.code, "input": data.input, "time_limit": 10},
            timeout=40,
        )
        if res.status_code == 429:
            raise HTTPException(status_code=429, detail="The code runner is busy or out of free runs. Try again later.")
        res.raise_for_status()
        result = res.json()
    except (requests.RequestException, ValueError) as error:
        print("Code runner error:", error)
        raise HTTPException(status_code=502, detail="Could not run the code. Please try again.")
    return {key: result.get(key) for key in ("output", "error", "status", "exit_code", "time", "truncated")}
