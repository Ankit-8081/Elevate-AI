from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
# ─────────────────────────────────────────────
# IMPORTS
# ─────────────────────────────────────────────
import os
import json
import uuid
import time
import base64
import tempfile
import traceback
import asyncio
from concurrent.futures import ThreadPoolExecutor
import uvicorn

from typing import List, Literal, Optional
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage

from fastapi import FastAPI, HTTPException, Depends, UploadFile, File, Form, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware

from dotenv import load_dotenv

# ── Internal modules ──
import storage
import presence
import code_runner
from Roadmap import Roadmap
from interview_ai import generate_question, evaluate_answer, analyze_video, transcribe, split_coding, INTERVIEW_SESSIONS
from groq import RateLimitError
from models import InterviewStart
from chatbot_service import ask_bot
from web_scraping import LinkedInScraper, NaukriScraper, SerpApiScraper, matched_skills, INTERN_TITLE
from agentic_workflow.resume_builder_agent.main import generate_resume
from agentic_workflow.resume_builder_agent.builder import as_page

# ── Auth router + shared utilities ──
from auth import (
    file_token, check_file_token,
    router as auth_router,
    verify_token,
    security,
    get_db,
    get_next_milestone,
    load_roadmap,
    limited,
    today_ist,
)

load_dotenv()

# ─────────────────────────────────────────────
# APP INIT
# ─────────────────────────────────────────────
app = FastAPI()
roadmap_engine = Roadmap()


@app.exception_handler(RequestValidationError)
def invalid_input(request: Request, error: RequestValidationError):
    # pages show "detail" as text, so send one sentence, not FastAPI's list
    first = error.errors()[0]
    message = first["msg"].removeprefix("Value error, ")
    return JSONResponse({"detail": f"{first['loc'][-1]}: {message}"}, status_code=422)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Register auth router ──
app.include_router(auth_router)
app.include_router(presence.router)
app.include_router(code_runner.router)

# ─────────────────────────────────────────────
# UPLOADS
# ─────────────────────────────────────────────
IMAGE_TYPES = {"png", "jpg", "jpeg", "gif", "webp"}
RESUME_TYPES = {"pdf", "doc", "docx"}
MB = 1024 * 1024

async def read_limited(file: UploadFile, max_mb: int) -> bytes:
    data = await file.read(max_mb * MB + 1)
    if len(data) > max_mb * MB:
        raise HTTPException(status_code=400, detail=f"File too large (max {max_mb}MB)")
    return data

async def read_upload(file: UploadFile, allowed: set, max_mb: int = 5):
    # The extension decides how StaticFiles serves it, so only allow known-safe ones
    ext = os.path.splitext(file.filename or "")[1].lower().lstrip(".")
    if ext not in allowed:
        raise HTTPException(status_code=400, detail=f"Allowed file types: {', '.join(sorted(allowed))}")
    return ext, await read_limited(file, max_mb)

# ─────────────────────────────────────────────
# AI / LLM SETUP
# ─────────────────────────────────────────────
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
if not GOOGLE_API_KEY:
    raise Exception("GOOGLE_API_KEY not set")

llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", api_key=GOOGLE_API_KEY, temperature=0)

# ─────────────────────────────────────────────
# PYDANTIC MODELS
# ─────────────────────────────────────────────
class BestJobRole(BaseModel):
    best_role: str = Field(description="Most suitable job role for the candidate")
    confidence: int = Field(description="Confidence score (0-100)")
    reasoning: str = Field(description="Why this role is suitable")

class WeakLineFeedback(BaseModel):
    weak_line: str = Field(description="The weakest or poorly written line from the resume")
    improved_version: str = Field(description="AI suggested improved version of that line")

class MarketReadiness(BaseModel):
    score: int = Field(description="Percentage Readiness of User")
    market_readiness: Literal[
        "Very weak resume", "Early stage candidate", "Moderate readiness",
        "Strong candidate", "Highly competitive candidate",
    ] = Field(description="User's Overall Job Market Readiness")
    key_strengths: List[str] = Field(description="Top professional strengths found")
    critical_gaps: List[str] = Field(description="Major missing qualifications")
    missing_keywords: List[str] = Field(description="Specific technical terms missing")
    weakest_line: WeakLineFeedback = Field(description="Weakest resume line with improved AI suggestion")
    skills: List[str] = Field(description="List of skills found in Resume")
    projects: List[str] = Field(description="List of projects found in resume")
    certifications: List[str] = Field(description="List certifications found in resume")

class RoadmapRequest(BaseModel):
    topic: str = Field(max_length=100)
    experience_level: str = Field(max_length=50)
    learning_style: str = Field(max_length=100)
    limit: int = Field(default=5, ge=1, le=10)
    language: str = Field(default="en", max_length=10)

class ProfileUpdate(BaseModel):
    name: str = Field(max_length=100)
    username: str = Field(max_length=100)
    phone: str = Field(max_length=30)
    bio: str = Field(max_length=2000)
    current_role: str = Field(max_length=150)
    target_role: str = Field(max_length=150)
    linkedin: str = Field(max_length=300)
    professional_links: list = Field(max_length=20)

class JobSearchRequest(BaseModel):
    query: str = Field(max_length=100)
    location: str = Field(max_length=100)
    sources: List[str] = Field(max_length=3)
    kind: Literal["job", "internship"] = "job"
    remote: bool = False

class ChatRequest(BaseModel):
    message: str = Field(max_length=4000)
    conversation_id: Optional[int] = None  # None starts a new chat

class RoadmapSkill(BaseModel):
    model_config = ConfigDict(extra="allow")
    name: str = Field(max_length=300)
    status: str = Field(max_length=30)

class RoadmapStage(BaseModel):
    model_config = ConfigDict(extra="allow")
    title: str = Field(max_length=300)
    skills: List[RoadmapSkill] = Field(max_length=100)

class SaveRoadmap(BaseModel):
    roadmap: List[RoadmapStage] = Field(max_length=20)

class ResumeGenerateRequest(BaseModel):
    session_id: str
    resume_data: dict

    @field_validator("resume_data")
    @classmethod
    def not_too_large(cls, value):
        if len(json.dumps(value)) > 20000:
            raise ValueError("The resume is too long")
        return value

class AddComment(BaseModel):
    comment: str = Field(max_length=1000)

# ─────────────────────────────────────────────
# DATABASE INIT
# ─────────────────────────────────────────────
def init_db():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY, name TEXT, username TEXT,
        email TEXT UNIQUE, password TEXT, phone TEXT, bio TEXT,
        linkedin TEXT, "current_role" TEXT, "target_role" TEXT,
        best_job_role TEXT, professional_links TEXT,
        profile_image TEXT, cover_image TEXT,
        market_readiness TEXT, skills TEXT, projects TEXT,
        certifications TEXT, resume TEXT, resume_analysis TEXT,
        roadmap TEXT, created_at TEXT, last_active_date TEXT,
        learning_streak INTEGER DEFAULT 0, profile_views INTEGER DEFAULT 0,
        login_streak INTEGER DEFAULT 1, last_login_date TEXT
    )""")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS chat_messages (
        id SERIAL PRIMARY KEY, user_email TEXT, "role" TEXT,
        message TEXT, response_time REAL, created_at TEXT
    )""")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS chat_conversations (
        id SERIAL PRIMARY KEY, user_email TEXT, title TEXT, updated_at TEXT
    )""")
    cursor.execute("ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS conversation_id INTEGER")
    # messages saved before chats existed become one "Earlier chat" per user
    cursor.execute("""
    WITH created AS (
        INSERT INTO chat_conversations (user_email, title, updated_at)
        SELECT user_email, 'Earlier chat', MAX(created_at) FROM chat_messages
        WHERE conversation_id IS NULL GROUP BY user_email
        RETURNING id, user_email
    )
    UPDATE chat_messages m SET conversation_id = created.id FROM created
    WHERE m.conversation_id IS NULL AND m.user_email = created.user_email
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS direct_messages (
        id SERIAL PRIMARY KEY, sender_id INTEGER, receiver_id INTEGER,
        message TEXT, created_at TEXT,
        deleted_for_sender INTEGER DEFAULT 0,
        deleted_for_receiver INTEGER DEFAULT 0,
        is_read INTEGER DEFAULT 0,
        file_url TEXT, file_type TEXT, file_name TEXT
    )""")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS feed_posts (
        id SERIAL PRIMARY KEY, user_email TEXT, content TEXT,
        type TEXT, tags TEXT, image TEXT, created_at TEXT
    )""")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS post_likes (
        id SERIAL PRIMARY KEY, post_id INTEGER, user_email TEXT,
        UNIQUE(post_id, user_email)
    )""")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS post_comments (
        id SERIAL PRIMARY KEY, post_id INTEGER,
        user_email TEXT, comment TEXT, created_at TEXT
    )""")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS friend_requests (
        id SERIAL PRIMARY KEY, sender_id INTEGER, receiver_id INTEGER,
        status TEXT DEFAULT 'pending', created_at TEXT
    )""")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS profile_views_log (
        viewer_id INTEGER, viewed_id INTEGER, viewed_at TEXT
    )""")

    cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen DOUBLE PRECISION")
    cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS show_online INTEGER DEFAULT 1")
    cursor.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS read_receipts INTEGER DEFAULT 1")
    # 1 = read while the reader had read receipts off, so the sender never sees it as read
    cursor.execute("ALTER TABLE direct_messages ADD COLUMN IF NOT EXISTS read_hidden INTEGER DEFAULT 0")

    # for the lists that are read most, including the chat polling
    for table, columns in (("direct_messages", "receiver_id, is_read"), ("direct_messages", "sender_id, receiver_id"),
                           ("friend_requests", "receiver_id"), ("friend_requests", "sender_id"),
                           ("post_comments", "post_id")):
        name = f"idx_{table}_{columns.replace(', ', '_')}"
        cursor.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({columns})")

    conn.commit()
    conn.close()

init_db()

# ─────────────────────────────────────────────
# AI HELPERS
# ─────────────────────────────────────────────
job_role_llm = llm.with_structured_output(BestJobRole)
structured_llm = llm.with_structured_output(MarketReadiness)

def predict_best_job_role(skills, projects, certifications):
    message = HumanMessage(content=f"""
You are an expert technical recruiter.
Given the following candidate profile:
Skills: {skills}
Projects: {projects}
Certifications: {certifications}

Your task:
- Identify the SINGLE most suitable job role for this candidate
- Be realistic (entry-level vs experienced matters)
- Prefer industry-standard roles

Return: best_role, confidence (0-100), reasoning
Rules:
- Do NOT invent skills
- Be precise (avoid vague roles like "Engineer")
- Match role to actual skill depth
""")
    return job_role_llm.invoke([message]).model_dump()

def analyze_resume(pdf_bytes: bytes, target_role: str):
    pdf_data = base64.b64encode(pdf_bytes).decode("utf-8")
    message = HumanMessage(content=[
        {
            "type": "text",
            "text": f"Analyze this resume against the target role: {target_role}. "
                    "You are an expert resume evaluator. Analyze the resume and return a structured evaluation matching the schema exactly. "
                    "Score 0-100, extract key_strengths (3-5), critical_gaps (3-5), missing_keywords (8-10), weakest_line with improvement, skills, projects, certifications. "
                    "Only use information present in the resume. Do not hallucinate.",
        },
        {"type": "media", "mime_type": "application/pdf", "data": pdf_data},
    ])
    result = structured_llm.invoke([message])
    return result.model_dump()

def translate_text(text, target_lang):
    if target_lang == "en":
        return text
    message = HumanMessage(content=f"Translate the following text into {target_lang}.\n\nText:\n{text}\n\nRules:\n- Keep technical meaning accurate\n- Do not translate URLs\n- Keep concise")
    return llm.invoke([message]).text

# ─────────────────────────────────────────────
# ROUTES
# ─────────────────────────────────────────────

# ── Audio ────────────────────────────────────
VOICE_LIMIT = "Voice limit reached for now. Please type instead."

def speech_to_text(data: bytes, content_type: str, language: str = None) -> str:
    try:
        return transcribe(data, content_type, language)
    except RateLimitError:
        raise HTTPException(status_code=429, detail=VOICE_LIMIT)
    except Exception:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Could not convert your speech. Please try again or type.")

@app.post("/audio/process", dependencies=[limited("/audio/process", 10)])
async def process_audio(file: UploadFile = File(...), language: str = Form(...)):
    data = await read_limited(file, 10)
    transcription = await asyncio.to_thread(speech_to_text, data, file.content_type, language)
    return {"original_language": language, "transcription": transcription}


# ── Dashboard ─────────────────────────────────
@app.get("/dashboard")
def dashboard(credentials: HTTPAuthorizationCredentials = Depends(security)):
    user_id = verify_token(credentials.credentials)
    return {"message": "Access granted", "user": user_id}


# ── Roadmap ───────────────────────────────────
@app.post("/roadmap", dependencies=[limited("/roadmap", 5)])
def generate_roadmap(data: RoadmapRequest):
    try:
        roadmap = roadmap_engine.get_roadmap(
            topic=data.topic,
            experience_level=data.experience_level,
            learning_style=data.learning_style,
            upper_limit=data.limit,
        )
        if data.language != "en":
            all_titles = [
                item["title"]
                for section in ["basic", "core", "advanced"]
                for item in roadmap.get(section, [])
                if item.get("title")
            ]
            translated = translate_text("\n".join(all_titles), data.language).split("\n")
            i = 0
            for section in ["basic", "core", "advanced"]:
                for item in roadmap.get(section, []):
                    if item.get("title") and i < len(translated):
                        item["title"] = translated[i]
                        i += 1
        return roadmap
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Something went wrong on the server")


@app.get("/roadmap/user")
def get_user_roadmap(credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT roadmap FROM users WHERE email=%s", (email,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="User not found")
    return {"roadmap": load_roadmap(row["roadmap"])}


@app.post("/roadmap/save")
def save_roadmap(data: SaveRoadmap, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET roadmap=%s WHERE email=%s", (json.dumps([stage.model_dump() for stage in data.roadmap]), email))
    conn.commit()
    conn.close()
    return {"message": "Roadmap saved"}


@app.post("/roadmap/reset")
def reset_roadmap_streak(credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET learning_streak=0, last_active_date=NULL WHERE email=%s", (email,))
    conn.commit()
    conn.close()
    return {"message": "Streak reset"}


# ── Profile ───────────────────────────────────
@app.post("/profile/update")
def update_profile(data: ProfileUpdate, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """UPDATE users SET name=%s, username=%s, phone=%s, bio=%s,
           "current_role"=%s, "target_role"=%s, linkedin=%s, professional_links=%s
           WHERE email=%s""",
        (data.name, data.username, data.phone, data.bio,
         data.current_role, data.target_role, data.linkedin,
         json.dumps(data.professional_links), email),
    )
    conn.commit()
    conn.close()
    return {"message": "Profile updated"}


def replace_user_file(email: str, column: str, url: str):
    # column is always one of our own constants, never user input
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(f"SELECT {column} AS old FROM users WHERE email=%s", (email,))
    row = cursor.fetchone()
    cursor.execute(f"UPDATE users SET {column}=%s WHERE email=%s", (url, email))
    conn.commit()
    conn.close()
    if row:
        storage.delete(row["old"])


@app.post("/profile/upload-image")
async def upload_profile_image(
    file: UploadFile = File(...),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    email = verify_token(credentials.credentials)
    ext, data = await read_upload(file, IMAGE_TYPES)
    url = await asyncio.to_thread(storage.save, "images", f"{uuid.uuid4()}.{ext}", data)
    replace_user_file(email, "profile_image", url)
    return {"profile_image": url}


@app.post("/profile/upload-cover")
async def upload_cover_image(
    file: UploadFile = File(...),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    email = verify_token(credentials.credentials)
    ext, data = await read_upload(file, IMAGE_TYPES)
    url = await asyncio.to_thread(storage.save, "images", f"{uuid.uuid4()}.{ext}", data)
    replace_user_file(email, "cover_image", url)
    return {"cover_image": url}


@app.post("/profile/upload-resume")
async def upload_resume(
    file: UploadFile = File(...),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    email = verify_token(credentials.credentials)
    ext, data = await read_upload(file, RESUME_TYPES)
    url = await asyncio.to_thread(storage.save, "resume-files", f"{uuid.uuid4()}.{ext}", data)
    replace_user_file(email, "resume", url)
    return {"resume": url}


@app.get("/images/{filename}")
def get_image(filename: str):
    return storage.serve("images", filename)


@app.get("/uploads/{filename}")
def get_upload(filename: str, request: Request, t: str = ""):
    # feed images are open; chat attachments sent before /chat-files need the token
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM direct_messages WHERE file_url=%s", (f"/uploads/{filename}",))
    is_chat_file = cursor.fetchone()
    conn.close()
    if not is_chat_file:
        return storage.serve("uploads", filename)
    check_file_token(filename, t)
    return storage.serve_private("uploads", filename, request.headers.get("range", ""))


@app.get("/chat-files/{filename}")
def get_chat_file(filename: str, request: Request, t: str = ""):
    check_file_token(filename, t)
    return storage.serve_private("chat-files", filename, request.headers.get("range", ""))


@app.get("/resume-files/{filename}")
def get_resume_file(filename: str, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT resume FROM users WHERE email=%s", (email,))
    row = cursor.fetchone()
    conn.close()
    if not row or row["resume"] != f"/resume-files/{filename}":
        raise HTTPException(status_code=404, detail="Resume not found")
    return storage.serve("resume-files", filename)


# ── Resume ────────────────────────────────────
@app.post("/upload-resume", dependencies=[limited("/upload-resume", 5)])
async def analyze_uploaded_resume(
    file: UploadFile = File(...),
    target_job: str = Form(..., max_length=100),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    try:
        email = verify_token(credentials.credentials)
        file_ext, contents = await read_upload(file, {"pdf"})  # the AI only reads PDFs
        if b"%PDF" not in contents[:1024]:
            raise HTTPException(status_code=400, detail="That file is not a valid PDF")

        # these AI calls block, so they run in a thread to keep the server answering others
        report = await asyncio.to_thread(analyze_resume, contents, target_job)
        best_job = await asyncio.to_thread(
            predict_best_job_role, report["skills"], report["projects"], report["certifications"])

        conn = get_db()
        cursor = conn.cursor()
        cursor.execute(
            """UPDATE users SET market_readiness=%s, skills=%s, projects=%s,
               certifications=%s, "target_role"=%s, resume_analysis=%s, best_job_role=%s
               WHERE email=%s""",
            (report["market_readiness"], json.dumps(report["skills"]),
             json.dumps(report["projects"]), json.dumps(report["certifications"]),
             target_job, json.dumps(report), best_job["best_role"], email),
        )
        conn.commit()
        conn.close()

        return {
            "ats_score": report["score"],
            "market_readiness": report["market_readiness"],
            "strengths": report["key_strengths"],
            "weaknesses": report["critical_gaps"],
            "missing_keywords": report["missing_keywords"],
            "suggestions": report["weakest_line"]["improved_version"],
            "weak_line": report["weakest_line"]["weak_line"],
            "recommended_job": best_job["best_role"],
            "job_confidence": best_job["confidence"],
            "job_reasoning": best_job["reasoning"],
        }
    except HTTPException:
        raise
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Something went wrong on the server")


@app.post("/resume/generate", dependencies=[limited("/resume/generate", 10)])
def generate_resume_api(
    data: ResumeGenerateRequest,
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    try:
        email = verify_token(credentials.credentials)
        reply = generate_resume(session_id=email, resume_data=data.resume_data)
        contact = data.resume_data.get("contact")
        html_resume = as_page(reply, contact.get("fullName", "") if isinstance(contact, dict) else "")
        return {"html": html_resume}
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="Something went wrong on the server")


# ── Jobs ──────────────────────────────────────
@app.post("/jobs/search", dependencies=[limited("/jobs/search", 5)])
def search_jobs(data: JobSearchRequest, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT skills FROM users WHERE email=%s", (email,))
    row = cursor.fetchone()
    conn.close()
    skills = json.loads(row["skills"]) if row and row["skills"] else []

    sources = {"linkedin": ("LinkedIn", LinkedInScraper), "naukri": ("Naukri", NaukriScraper),
               "web": ("Web", SerpApiScraper)}
    internship = data.kind == "internship"
    if internship:
        sources.pop("naukri")  # its scraper has no internship filter
    chosen = [sources[s] for s in dict.fromkeys(data.sources) if s in sources]

    def search(name, scraper):
        if not internship:
            return scraper().fetch_jobs(data.query, data.location)

        def build():
            found = scraper().fetch_jobs(data.query, data.location, internship=True, remote=data.remote)
            found = [j for j in found if INTERN_TITLE.search(j["title"] or "")]
            if not found:
                raise LookupError  # an empty answer may be a temporary block, so do not keep it
            return found

        key = ("internship", name, data.query.strip().lower(), data.location.strip().lower(), data.remote)
        try:
            return cached(key, INTERNSHIP_CACHE_SECONDS, build)
        except LookupError:
            return []
    results, failed = [], []
    # all sources at once, and one failing must not lose the others
    with ThreadPoolExecutor(max_workers=3) as pool:
        running = [(name, pool.submit(search, name, scraper)) for name, scraper in chosen]
        for name, task in running:
            try:
                for j in map(dict, task.result()):  # copies: cached jobs are shared by all users
                    j["source"] = name
                    j["matched_skills"] = matched_skills(skills, j.pop("match_text", ""))
                    results.append(j)
            except Exception as e:
                # only the error type: the message can contain the API key in the URL
                print(f"Job search: {name} failed ({type(e).__name__})")
                failed.append(name)
    return {"jobs": results, "failed": failed, "has_skills": bool(skills)}


@app.get("/user/best-job")
def get_best_job(credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT best_job_role FROM users WHERE email=%s", (email,))
    row = cursor.fetchone()
    conn.close()
    return {"best_job_role": row["best_job_role"] if row else None}


# ── AI Chat ───────────────────────────────────
def require_own_chat(cursor, conversation_id: int, email: str):
    cursor.execute("SELECT 1 FROM chat_conversations WHERE id=%s AND user_email=%s", (conversation_id, email))
    if not cursor.fetchone():
        raise HTTPException(status_code=404, detail="Chat not found")


@app.post("/ai/chat", dependencies=[limited("/ai/chat", 20)])
def chat_ai(data: ChatRequest, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    chat_id = data.conversation_id
    history = []
    if chat_id is not None:
        conn = get_db()
        cursor = conn.cursor()
        require_own_chat(cursor, chat_id, email)
        cursor.execute(
            "SELECT role, message FROM chat_messages WHERE conversation_id=%s ORDER BY id DESC LIMIT 20",
            (chat_id,),
        )
        history = cursor.fetchall()[::-1]
        conn.close()

    start = time.time()
    response = ask_bot(email, data.message, history)
    response_time = round(time.time() - start, 2)

    now = datetime.utcnow().isoformat()
    conn = get_db()
    cursor = conn.cursor()
    if chat_id is None:  # created only once there is a reply, so no empty chats
        cursor.execute(
            "INSERT INTO chat_conversations (user_email, title, updated_at) VALUES (%s, %s, %s) RETURNING id",
            (email, " ".join(data.message.split())[:40], now),
        )
        chat_id = cursor.fetchone()["id"]
    else:
        cursor.execute("UPDATE chat_conversations SET updated_at=%s WHERE id=%s", (now, chat_id))
    cursor.execute(
        "INSERT INTO chat_messages (user_email, role, message, created_at, conversation_id) VALUES (%s, %s, %s, %s, %s)",
        (email, "user", data.message, now, chat_id),
    )
    cursor.execute(
        "INSERT INTO chat_messages (user_email, role, message, response_time, created_at, conversation_id) VALUES (%s, %s, %s, %s, %s, %s)",
        (email, "ai", response, response_time, now, chat_id),
    )
    conn.commit()
    conn.close()
    return {"reply": response, "response_time": response_time, "conversation_id": chat_id}


@app.get("/ai/chats")
def list_chats(credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, title FROM chat_conversations WHERE user_email=%s ORDER BY updated_at DESC", (email,)
    )
    chats = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return {"chats": chats}


@app.get("/ai/chats/{chat_id}")
def get_chat(chat_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    require_own_chat(cursor, chat_id, email)
    cursor.execute(
        "SELECT role, message, response_time FROM chat_messages WHERE conversation_id=%s ORDER BY id", (chat_id,)
    )
    rows = cursor.fetchall()
    conn.close()
    return {"messages": [
        {"role": r["role"], "content": r["message"], "responseTime": r["response_time"]} for r in rows
    ]}


@app.delete("/ai/chats/{chat_id}")
def delete_chat(chat_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    require_own_chat(cursor, chat_id, email)
    cursor.execute("DELETE FROM chat_messages WHERE conversation_id=%s", (chat_id,))
    cursor.execute("DELETE FROM chat_conversations WHERE id=%s", (chat_id,))
    conn.commit()
    conn.close()
    return {"message": "Chat deleted"}


# ── Interview ─────────────────────────────────
INTERVIEW_LENGTH = 5

AI_LIMIT = "The AI's usage limit is reached for now. Please try again later."

@app.post("/interview/start", dependencies=[limited("/interview/start", 10)])
def start_interview(data: InterviewStart, credentials: HTTPAuthorizationCredentials = Depends(security)):
    session_id = str(uuid.uuid4())
    try:
        question, coding = split_coding(generate_question(role=data.role, difficulty=data.difficulty))
    except RateLimitError:
        raise HTTPException(status_code=429, detail=AI_LIMIT)
    INTERVIEW_SESSIONS[session_id] = {
        "user": verify_token(credentials.credentials), "role": data.role, "difficulty": data.difficulty,
        "question_number": 1, "questions": [question], "answers": [], "scores": [],
    }
    return {"session_id": session_id, "question": question, "difficulty": data.difficulty, "question_number": 1, "coding": coding}


@app.post("/interview/transcribe", dependencies=[limited("/interview/transcribe", 10)])
def transcribe_answer(audio: UploadFile = File(...)):
    data = audio.file.read(10 * MB + 1)
    if len(data) > 10 * MB:
        raise HTTPException(status_code=400, detail="Recording too large (max 10MB)")
    return {"text": speech_to_text(data, audio.content_type)}


# plain def: FastAPI runs it in a thread, so one slow evaluation doesn't freeze everyone else
@app.post("/interview/submit", dependencies=[limited("/interview/submit", 10)])
def submit_answer(
    session_id: str = Form(...),
    answer: str = Form(..., max_length=12000),
    video: UploadFile = File(None),
):
    session = INTERVIEW_SESSIONS.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="This interview expired. Please start again.")

    number = session["question_number"]
    last = number >= INTERVIEW_LENGTH
    # shortcut: long answers are cut in the review to stay within the model's per-minute token limit
    history = "\n\n".join(
        f"Q: {q}\nA: {a[:600]}\nScore: {sc}/100"
        for q, a, sc in zip(session["questions"], session["answers"], session["scores"])
    ) if last else None
    try:
        result = evaluate_answer(session["role"], session["questions"][-1], answer,
                                 asked=None if last else session["questions"], history=history)
        next_question = result["next_question"]
        score = result["score"]
        next_difficulty = "Hard" if score > 80 else "Easy" if score < 40 else "Medium"
        if not last and not next_question:  # the model skipped the marker
            next_question = generate_question(role=session["role"], difficulty=next_difficulty)
        next_question, next_coding = split_coding(next_question)
    except RateLimitError:
        raise HTTPException(status_code=429, detail=AI_LIMIT)

    # body language is a bonus: if it fails, the answer is still scored
    video_feedback = None
    if video:
        data = video.file.read(50 * MB + 1)
        if 0 < len(data) <= 50 * MB:
            try:
                video_feedback = analyze_video(data)
            except Exception:
                traceback.print_exc()
                video_feedback = "**Video feedback**\nNot available for this answer."

    session["answers"].append(answer)
    session["scores"].append(score)
    session["done"] = last
    if not last:
        session["difficulty"] = next_difficulty
        session["questions"].append(next_question)
        session["question_number"] += 1

    return {
        "analysis": result["analysis"],
        "score": score,
        "video_feedback": video_feedback,
        "next_question": None if last else next_question,
        "next_coding": not last and next_coding,
        "overall": result["overall"] if last else None,
        "difficulty": next_difficulty,
        "question_number": session["question_number"],
    }


# ── Streak ────────────────────────────────────
@app.post("/streak/update")
def update_streak(credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT learning_streak, last_active_date FROM users WHERE email=%s", (email,))
    user = cursor.fetchone()
    if not user:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")

    streak = user["learning_streak"] or 0
    last_active = user["last_active_date"]
    today = today_ist()

    if not last_active:
        streak = 1
    else:
        diff = (today - datetime.strptime(last_active, "%Y-%m-%d").date()).days
        if diff == 0:
            conn.close()
            return {"streak": streak}
        streak = streak + 1 if diff == 1 else 1

    cursor.execute("UPDATE users SET learning_streak=%s, last_active_date=%s WHERE email=%s",
                   (streak, today.isoformat(), email))
    conn.commit()
    conn.close()
    return {"streak": streak}


# ── Stats ─────────────────────────────────────
_cache = {}
INTERNSHIP_CACHE_SECONDS = 6 * 3600  # repeat searches must not use up the search quota


def cached(key, seconds, build):
    """Reuses a result that is slow to build. Per server process, so it can be `seconds` old."""
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < seconds:
        return hit[1]
    value = build()
    if len(_cache) > 500:  # search keys come from users, so this must not grow for ever
        _cache.clear()
    _cache[key] = (time.monotonic(), value)
    return value


def build_stats():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) AS n FROM users")
    total_users = cursor.fetchone()["n"]
    cursor.execute("SELECT projects, skills FROM users")
    rows = cursor.fetchall()
    total_projects = sum(len(json.loads(r["projects"])) for r in rows if r["projects"])
    total_skills = sum(len(json.loads(r["skills"])) for r in rows if r["skills"])
    conn.close()
    return {"totalUsers": total_users, "totalProjects": total_projects, "totalSkills": total_skills}


@app.get("/stats")
def get_stats():  # public on purpose: the landing page shows these totals
    return cached("stats", 300, build_stats)


# ── User / Social ─────────────────────────────
@app.get("/user/{user_id}")
def get_user_profile(user_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    current = cursor.fetchone()
    if not current:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")
    current_user_id = current["id"]

    cursor.execute("SELECT * FROM users WHERE id=%s", (user_id,))
    user = cursor.fetchone()
    if not user:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")

    if current_user_id != user_id:
        cursor.execute(
            "SELECT viewed_at FROM profile_views_log WHERE viewer_id=%s AND viewed_id=%s ORDER BY viewed_at DESC LIMIT 1",
            (current_user_id, user_id),
        )
        last_view = cursor.fetchone()
        now = datetime.utcnow()
        if not last_view or (now - datetime.fromisoformat(last_view["viewed_at"])).total_seconds() > 3600:
            cursor.execute(
                "INSERT INTO profile_views_log (viewer_id, viewed_id, viewed_at) VALUES (%s, %s, %s)",
                (current_user_id, user_id, now.isoformat()),
            )
            cursor.execute("UPDATE users SET profile_views = profile_views + 1 WHERE id=%s", (user_id,))

    roadmap = load_roadmap(user["roadmap"])
    conn.commit()
    conn.close()

    return {
        "id": user["id"],
        "name": user["name"],
        "username": user["username"],
        "email": user["email"] if current_user_id == user_id else None,
        "phone": user["phone"] if current_user_id == user_id else None,
        "bio": user["bio"],
        "linkedin": user["linkedin"],
        "current_role": user["current_role"],
        "target_role": user["target_role"],
        "profile_image": user["profile_image"],
        "cover_image": user["cover_image"],
        "resume": user["resume"] if current_user_id == user_id else None,
        "professional_links": json.loads(user["professional_links"]) if user["professional_links"] else [],
        "market_readiness": user["market_readiness"],
        "skills": json.loads(user["skills"]) if user["skills"] else [],
        "projects": json.loads(user["projects"]) if user["projects"] else [],
        "certifications": json.loads(user["certifications"]) if user["certifications"] else [],
        "roadmap": roadmap,
        "next_milestone": get_next_milestone(roadmap),
        "learning_streak": user["learning_streak"],
        "login_streak": user["login_streak"],
    }


def build_leaderboard():
    """Everything about the leaderboard that is the same for every viewer."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id, name, "current_role", skills, projects, roadmap, profile_image, profile_views FROM users')
    rows = cursor.fetchall()
    conn.close()

    skill_counter = {}
    users = []

    for r in rows:
        skills = json.loads(r["skills"]) if r["skills"] else []
        projects = json.loads(r["projects"]) if r["projects"] else []
        roadmap = load_roadmap(r["roadmap"])
        modules_completed = sum(
            1 for stage in roadmap for s in stage["skills"] if s["status"] == "Completed"
        )
        for skill in skills:
            skill_counter[skill] = skill_counter.get(skill, 0) + 1
        users.append({
            "id": r["id"], "name": r["name"],
            "role": r["current_role"] or "Developer", "location": "Global",
            "profile_image": r["profile_image"],
            "projectsBuilt": len(projects), "modulesCompleted": modules_completed,
            "skillsMastered": len(skills),
            "profileViews": r["profile_views"] if "profile_views" in r.keys() else 0,
            "badges": ["Verified"],
        })

    trending_skill = max(skill_counter, key=skill_counter.get) if skill_counter else ""
    return {"totalUsers": len(users), "trendingSkill": trending_skill, "users": users}


@app.get("/api/leaderboard")
def leaderboard(credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    me = cursor.fetchone()["id"]
    cursor.execute(
        """SELECT sender_id, receiver_id, status FROM friend_requests
           WHERE (status='accepted' AND (sender_id=%s OR receiver_id=%s))
              OR (status='pending' AND sender_id=%s)""",
        (me, me, me),
    )
    links = cursor.fetchall()
    conn.close()

    friends = {f["receiver_id"] if f["sender_id"] == me else f["sender_id"]
               for f in links if f["status"] == "accepted"}
    sent_to = {f["receiver_id"] for f in links if f["status"] == "pending"}

    board = cached("leaderboard", 60, build_leaderboard)
    users = [{**u, "isFriend": u["id"] in friends, "requestSent": u["id"] in sent_to} for u in board["users"]]
    return {**board, "users": users}


# ── Friends ───────────────────────────────────
@app.post("/friends/request/{receiver_id}")
def send_request(receiver_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    sender = cursor.fetchone()
    if not sender:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")
    sender_id = sender["id"]

    if sender_id == receiver_id:
        conn.close()
        raise HTTPException(status_code=400, detail="Cannot send request to yourself")

    cursor.execute(
        "SELECT * FROM friend_requests WHERE ((sender_id=%s AND receiver_id=%s) OR (sender_id=%s AND receiver_id=%s)) AND status IN ('pending', 'accepted')",
        (sender_id, receiver_id, receiver_id, sender_id),
    )
    if cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=400, detail="Request already sent")

    cursor.execute(
        "INSERT INTO friend_requests (sender_id, receiver_id, created_at) VALUES (%s, %s, %s)",
        (sender_id, receiver_id, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()
    return {"message": "Request sent"}


@app.get("/friends/requests")
def get_requests(credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    user_id = cursor.fetchone()["id"]
    cursor.execute(
        "SELECT fr.id, u.id as sender_id, u.name, u.profile_image FROM friend_requests fr JOIN users u ON fr.sender_id = u.id WHERE fr.receiver_id=%s AND fr.status='pending'",
        (user_id,),
    )
    requests = cursor.fetchall()
    conn.close()
    return [dict(r) for r in requests]


@app.post("/friends/respond/{request_id}")
def respond_request(request_id: int, action: str, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    user_id = cursor.fetchone()["id"]
    cursor.execute("SELECT receiver_id FROM friend_requests WHERE id=%s", (request_id,))
    req = cursor.fetchone()
    if not req:
        conn.close()
        raise HTTPException(status_code=404, detail="Request not found")
    if req["receiver_id"] != user_id:
        conn.close()
        raise HTTPException(status_code=403, detail="Not allowed")
    status = "accepted" if action == "accept" else "rejected"
    cursor.execute("UPDATE friend_requests SET status=%s WHERE id=%s", (status, request_id))
    conn.commit()
    conn.close()
    return {"message": f"Request {status}"}


@app.get("/friends")
def get_friends(credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    user_id = cursor.fetchone()["id"]
    cursor.execute(
        "SELECT u.id, u.name, u.profile_image FROM friend_requests fr JOIN users u ON (u.id = fr.sender_id OR u.id = fr.receiver_id) WHERE fr.status='accepted' AND (fr.sender_id=%s OR fr.receiver_id=%s) AND u.id != %s",
        (user_id, user_id, user_id),
    )
    friends = cursor.fetchall()
    conn.close()
    return [dict(f) for f in friends]


@app.delete("/friends/remove/{user_id}")
def remove_friend(user_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    current_user_id = cursor.fetchone()["id"]
    cursor.execute(
        "DELETE FROM friend_requests WHERE status='accepted' AND ((sender_id=%s AND receiver_id=%s) OR (sender_id=%s AND receiver_id=%s))",
        (current_user_id, user_id, user_id, current_user_id),
    )
    conn.commit()
    conn.close()
    return {"message": "Friend removed"}


# ── Feed ──────────────────────────────────────
def parse_tags(text):
    """A list of short strings, or None if it is anything else."""
    try:
        tags = json.loads(text or "[]")
    except ValueError:
        return None
    ok = isinstance(tags, list) and len(tags) <= 10 and all(isinstance(t, str) and len(t) <= 50 for t in tags)
    return tags if ok else None


@app.post("/feed/create")
async def create_post(
    content: str = Form("", max_length=5000),
    tags: str = Form("[]"),
    file: UploadFile = File(None),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    email = verify_token(credentials.credentials)
    if parse_tags(tags) is None:
        raise HTTPException(status_code=400, detail="Invalid tags")
    image_path = None
    if file:
        ext, data = await read_upload(file, IMAGE_TYPES)
        filename = f"{uuid.uuid4()}.{ext}"
        image_path = await asyncio.to_thread(storage.save, "uploads", filename, data)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO feed_posts (user_email, content, type, tags, image, created_at) VALUES (%s, %s, %s, %s, %s, %s)",
        (email, content, "POST", tags, image_path, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()
    return {"message": "Post created"}


FEED_PAGE = 20


@app.get("/feed")
def get_feed(before: Optional[int] = None, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """SELECT f.*, u.name, u.profile_image,
             (SELECT COUNT(*) FROM post_likes l WHERE l.post_id = f.id) AS likes,
             EXISTS(SELECT 1 FROM post_likes l WHERE l.post_id = f.id AND l.user_email = %s) AS liked,
             (SELECT COUNT(*) FROM post_comments c WHERE c.post_id = f.id) AS comments
           FROM feed_posts f JOIN users u ON f.user_email = u.email
           WHERE %s::int IS NULL OR f.id < %s
           ORDER BY f.id DESC LIMIT %s""",
        (email, before, before, FEED_PAGE + 1),  # one extra row tells us whether there is more
    )
    rows = cursor.fetchall()
    result = []
    for p in rows[:FEED_PAGE]:
        result.append({
            "id": p["id"], "content": p["content"], "image": p["image"],
            "type": p["type"], "tags": parse_tags(p["tags"]) or [],
            "created_at": p["created_at"], "likes": p["likes"], "liked": p["liked"], "comments": p["comments"],
            "author": {"name": p["name"], "avatar": p["profile_image"] or "👤"},
            "is_mine": p["user_email"] == email,
        })
    conn.close()
    return {"posts": result, "has_more": len(rows) > FEED_PAGE}


@app.post("/feed/like/{post_id}")
def like_post(post_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM post_likes WHERE post_id=%s AND user_email=%s", (post_id, email))
    if cursor.fetchone():
        cursor.execute("DELETE FROM post_likes WHERE post_id=%s AND user_email=%s", (post_id, email))
        liked = False
    else:
        cursor.execute("INSERT INTO post_likes (post_id, user_email) VALUES (%s, %s)", (post_id, email))
        liked = True
    cursor.execute("SELECT COUNT(*) AS n FROM post_likes WHERE post_id=%s", (post_id,))
    likes = cursor.fetchone()["n"]
    conn.commit()
    conn.close()
    return {"liked": liked, "likes": likes}


@app.post("/feed/comment/{post_id}")
def add_comment(post_id: int, data: AddComment, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO post_comments (post_id, user_email, comment, created_at) VALUES (%s, %s, %s, %s)",
        (post_id, email, data.comment, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()
    return {"message": "Comment added"}


@app.delete("/feed/comment/{comment_id}")
def delete_comment(comment_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT user_email FROM post_comments WHERE id=%s", (comment_id,))
    comment = cursor.fetchone()
    if not comment:
        conn.close()
        raise HTTPException(status_code=404, detail="Comment not found")
    if comment["user_email"] != email:
        conn.close()
        raise HTTPException(status_code=403, detail="Not allowed")
    cursor.execute("DELETE FROM post_comments WHERE id=%s", (comment_id,))
    conn.commit()
    conn.close()
    return {"message": "Comment deleted"}


@app.delete("/feed/post/{post_id}")
def delete_post(post_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT user_email, image FROM feed_posts WHERE id=%s", (post_id,))
    post = cursor.fetchone()
    if not post:
        conn.close()
        raise HTTPException(status_code=404, detail="Post not found")
    if post["user_email"] != email:
        conn.close()
        raise HTTPException(status_code=403, detail="Not allowed")
    cursor.execute("DELETE FROM post_likes WHERE post_id=%s", (post_id,))
    cursor.execute("DELETE FROM post_comments WHERE post_id=%s", (post_id,))
    cursor.execute("DELETE FROM feed_posts WHERE id=%s", (post_id,))
    conn.commit()
    conn.close()
    storage.delete(post["image"])
    return {"message": "Post deleted"}


@app.get("/feed/comments/{post_id}", dependencies=[limited("comments", 60, 20000)])
def get_comments(post_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT c.*, u.name, u.profile_image FROM post_comments c JOIN users u ON c.user_email = u.email WHERE c.post_id=%s ORDER BY c.created_at DESC",
        (post_id,),
    )
    comments = cursor.fetchall()
    conn.close()
    return {"comments": [
        {**{k: v for k, v in c.items() if k != "user_email"}, "is_mine": c["user_email"] == email}
        for c in comments
    ]}


# ── Messages ──────────────────────────────────
@app.post("/messages/send")
async def send_message(
    receiver_id: int = Form(...),
    message: str = Form("", max_length=5000),
    file: UploadFile = File(None),
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    sender = cursor.fetchone()
    if not sender:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")
    sender_id = sender["id"]

    cursor.execute("SELECT id FROM users WHERE id=%s", (receiver_id,))
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Receiver not found")

    if sender_id == receiver_id:
        conn.close()
        raise HTTPException(status_code=400, detail="You cannot message yourself")

    cursor.execute(
        "SELECT * FROM friend_requests WHERE status='accepted' AND ((sender_id=%s AND receiver_id=%s) OR (sender_id=%s AND receiver_id=%s))",
        (sender_id, receiver_id, receiver_id, sender_id),
    )
    if not cursor.fetchone():
        conn.close()
        raise HTTPException(status_code=403, detail="You can only message friends")

    if not message and not file:
        conn.close()
        raise HTTPException(status_code=400, detail="Message or file required")

    file_url = file_type = file_name = None
    if file:
        contents = await read_limited(file, 10)
        allowed = ["image/png", "image/jpeg", "image/jpg", "application/pdf", "video/mp4", "audio/mpeg"]
        if file.content_type not in allowed:
            raise HTTPException(status_code=400, detail="Unsupported file type")
        ext = file.filename.split(".")[-1].lower()
        if ext not in ["png", "jpg", "jpeg", "pdf", "mp4", "mp3"]:
            raise HTTPException(status_code=400, detail="Invalid file extension")
        filename = f"{uuid.uuid4()}.{ext}"
        file_url = await asyncio.to_thread(storage.save, "chat-files", filename, contents)
        file_type = file.content_type
        file_name = file.filename

    cursor.execute(
        "INSERT INTO direct_messages (sender_id, receiver_id, message, file_url, file_type, file_name, created_at, is_read) VALUES (%s, %s, %s, %s, %s, %s, %s, 0)",
        (sender_id, receiver_id, message, file_url, file_type, file_name, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()
    return {"message": "sent successfully", "data": {"receiver_id": receiver_id, "text": message, "file": file_url}}


@app.get("/messages/inbox")
def get_inbox(credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    user_id = cursor.fetchone()["id"]

    # one row per conversation: its latest message the user hasn't deleted
    cursor.execute(
        """WITH mine AS (
             SELECT *, CASE WHEN sender_id = %(me)s THEN receiver_id ELSE sender_id END AS other_id
             FROM direct_messages WHERE sender_id = %(me)s OR receiver_id = %(me)s
           ),
           latest AS (
             SELECT DISTINCT ON (other_id) other_id, sender_id, message, file_type, created_at
             FROM mine
             WHERE (sender_id = %(me)s AND deleted_for_sender = 0)
                OR (receiver_id = %(me)s AND deleted_for_receiver = 0)
             ORDER BY other_id, created_at DESC
           )
           SELECT u.id, u.name, u.profile_image, l.sender_id, l.message, l.file_type,
             (SELECT COUNT(*) FROM mine m WHERE m.other_id = l.other_id
                AND m.receiver_id = %(me)s AND m.is_read = 0) AS unread_count
           FROM latest l JOIN users u ON u.id = l.other_id
           ORDER BY (SELECT MAX(created_at) FROM mine m WHERE m.other_id = l.other_id) DESC""",
        {"me": user_id},
    )
    conversations = [{
        "user_id": r["id"], "name": r["name"],
        "profile_image": r["profile_image"] or "",
        "last_message": r["message"] if r["message"] else f"📎 {r['file_type'] or 'File'}",
        "last_sender_id": r["sender_id"], "unread_count": r["unread_count"],
    } for r in cursor.fetchall()]

    cursor.execute(
        """SELECT u.id, u.name, u.profile_image,
             EXISTS (SELECT 1 FROM direct_messages m
                     WHERE (m.sender_id = %(me)s AND m.receiver_id = u.id)
                        OR (m.sender_id = u.id AND m.receiver_id = %(me)s)) AS has_messages
           FROM friend_requests fr
           JOIN users u ON u.id = CASE WHEN fr.sender_id = %(me)s THEN fr.receiver_id ELSE fr.sender_id END
           WHERE fr.status = 'accepted' AND %(me)s IN (fr.sender_id, fr.receiver_id)
           ORDER BY fr.id DESC""",
        {"me": user_id},
    )
    friends = cursor.fetchall()
    conn.close()

    friend_ids = {f["id"] for f in friends}
    for chat in conversations:
        chat["is_friend"] = chat["user_id"] in friend_ids
    # friends nobody has messaged yet; a deleted chat has messages, so it stays deleted
    new_friends = [{
        "user_id": f["id"], "name": f["name"], "profile_image": f["profile_image"] or "",
        "last_message": "Say hi 👋", "last_sender_id": None, "unread_count": 0, "is_friend": True,
    } for f in friends if not f["has_messages"]]
    return new_friends + conversations


@app.delete("/messages/conversation/{user_id}")
def delete_conversation(user_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    current_user_id = cursor.fetchone()["id"]
    cursor.execute(
        """UPDATE direct_messages SET
           deleted_for_sender = CASE WHEN sender_id=%s THEN 1 ELSE deleted_for_sender END,
           deleted_for_receiver = CASE WHEN receiver_id=%s THEN 1 ELSE deleted_for_receiver END
           WHERE (sender_id=%s AND receiver_id=%s) OR (sender_id=%s AND receiver_id=%s)""",
        (current_user_id, current_user_id, current_user_id, user_id, user_id, current_user_id),
    )
    conn.commit()
    conn.close()
    return {"message": "Conversation deleted"}


@app.delete("/messages/{message_id}")
def delete_message(
    message_id: int,
    delete_for_everyone: bool = False,
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM users WHERE email=%s", (email,))
    user_id = cursor.fetchone()["id"]
    cursor.execute("SELECT sender_id, receiver_id, file_url FROM direct_messages WHERE id=%s", (message_id,))
    msg = cursor.fetchone()
    if not msg:
        conn.close()
        raise HTTPException(status_code=404, detail="Message not found")

    if delete_for_everyone and user_id == msg["sender_id"]:
        cursor.execute("UPDATE direct_messages SET deleted_for_sender=1, deleted_for_receiver=1 WHERE id=%s", (message_id,))
        storage.delete(msg["file_url"])
    elif user_id == msg["sender_id"]:
        cursor.execute("UPDATE direct_messages SET deleted_for_sender=1 WHERE id=%s", (message_id,))
    elif user_id == msg["receiver_id"]:
        cursor.execute("UPDATE direct_messages SET deleted_for_receiver=1 WHERE id=%s", (message_id,))
    else:
        conn.close()
        raise HTTPException(status_code=403, detail="Not allowed")

    conn.commit()
    conn.close()
    return {"message": "deleted"}


@app.get("/messages/{user_id}")
def get_messages(user_id: int, credentials: HTTPAuthorizationCredentials = Depends(security)):
    email = verify_token(credentials.credentials)
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT id, read_receipts FROM users WHERE email=%s", (email,))
    me = cursor.fetchone()
    current_user_id = me["id"]
    if current_user_id == user_id:
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid conversation")
    cursor.execute(
        "UPDATE direct_messages SET is_read=1, read_hidden=%s WHERE sender_id=%s AND receiver_id=%s AND is_read=0",
        (0 if me["read_receipts"] else 1, user_id, current_user_id),
    )
    cursor.execute(
        "SELECT dm.*, u.profile_image, u.name as sender_name FROM direct_messages dm JOIN users u ON dm.sender_id = u.id WHERE (dm.sender_id=%s AND dm.receiver_id=%s AND dm.deleted_for_sender=0) OR (dm.sender_id=%s AND dm.receiver_id=%s AND dm.deleted_for_receiver=0) ORDER BY dm.created_at ASC",
        (current_user_id, user_id, user_id, current_user_id),
    )
    messages = cursor.fetchall()
    conn.commit()
    conn.close()
    result = [dict(m) for m in messages]
    for m in result:  # only the two people in this conversation get here
        hidden = m.pop("read_hidden")
        if m["sender_id"] == current_user_id:
            # with receipts off you can't see other people's either
            m["seen"] = bool(m["is_read"] and not hidden and me["read_receipts"])
            m["is_read"] = int(m["seen"])
        if m["file_url"]:
            m["file_url"] += "?t=" + file_token(m["file_url"].rsplit("/", 1)[-1])
    return result


# ─────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
