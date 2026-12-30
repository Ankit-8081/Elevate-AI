# 🚀 Elevate AI

![Frontend](https://img.shields.io/badge/Frontend-React%2019-blue)
![Backend](https://img.shields.io/badge/Backend-FastAPI-green)
![AI](https://img.shields.io/badge/AI-LangChain-orange)
![Database](https://img.shields.io/badge/Database-PostgreSQL-blue)
![License](https://img.shields.io/badge/License-MIT-yellow)
![Deployed](https://img.shields.io/badge/Deployed-Vercel%20%2B%20Render-black)

**Elevate AI** is an AI-powered career platform. Analyse your resume, find your skill gaps, follow a learning roadmap, practise interviews with voice, video and live code, search for jobs and connect with other learners, all in one place.

- **Live app:** [elevate-ai-one.vercel.app](https://elevate-ai-one.vercel.app)
- **API docs:** [elevate-ai-kwat.onrender.com/docs](https://elevate-ai-kwat.onrender.com/docs)

> The backend runs on a free tier, so the first request after a quiet spell can take up to a minute.

---

## ✨ Features

### 📄 Resume tools
- **Resume analyser:** upload a PDF and get your skills, gaps and suggestions for a target role
- **Resume builder:** fill in your details (CGPA, GPA or percentage) and refine the result by chatting with AI

### 🎥 AI interview simulator
- Five questions for any job title, getting harder or easier based on your answers
- Answer by typing or speaking, with live text while you talk
- Coding questions open a split screen with a code editor you can run
- Strict scoring per answer, plus overall feedback at the end
- Body language feedback from your camera (optional)

### 💻 Code editor
- 14 languages: Python, JavaScript, TypeScript, C, C++, Java, C#, Go, Rust, Kotlin, Swift, PHP, Ruby and SQL
- Program input, output and errors, with code run in an external sandbox
- Separate run limits for interviews, so practice never blocks an interview

### 🤖 AI career assistant
- Saved chat history with separate conversations
- Answers that take your profile into account
- Voice input

### 🗺️ Roadmap and dashboard
- Role-specific learning paths with resources
- Skill tracking, readiness score and login streak

### 🎓 Internship search
- Results from LinkedIn and the web, with a work from home filter and matching skills
- Links to Internshala, Wellfound, Y Combinator and GeeksforGeeks

### 🔍 Job search
- Results from LinkedIn, Naukri and the web

### 👥 Social
- Profiles, feed, likes, comments and leaderboard
- Friends, private messages with attachments, online status and read receipts
- Privacy switches for online status and read receipts

---

## 🛠️ Tech stack

| Layer | Technology |
|---|---|
| Frontend | React 19, Vite 7, React Router 7, Tailwind CSS, CodeMirror |
| Backend | FastAPI (Python 3.11) |
| Database | PostgreSQL on Neon |
| Auth | JWT and bcrypt |
| AI frameworks | LangChain, LangGraph |
| File storage | Cloudinary |
| Hosting | Vercel (frontend), Render (backend) |

| External service | Used for |
|---|---|
| Groq (`gpt-oss`) | Chat, interview questions and scoring, roadmap, resume builder |
| Groq (Whisper) | Speech to text |
| Google Gemini | Resume analysis, video feedback |
| Tavily | Finding learning resources |
| OnlineCompiler.io | Running code |
| Apify, SerpAPI | Job listings |

---

## 🧠 Architecture

```
Browser ── React app (Vercel)
              │  REST + JWT
              ▼
        FastAPI (Render) ──► Groq, Gemini, Tavily, OnlineCompiler, Apify, SerpAPI
              │
              ├──► Neon PostgreSQL   (users, chats, messages, roadmaps)
              └──► Cloudinary        (images, resumes, attachments)
```

---

## ⚙️ Run it locally

**You need:** Python 3.11, Node.js 20.19 or newer, and a PostgreSQL database (a free [Neon](https://neon.tech) project works).

### 1. Clone

```bash
git clone https://github.com/Ankit-8081/Elevate-AI.git
cd Elevate-AI
```

### 2. Backend

```bash
cd Backend
python -m venv venv

# Windows (Git Bash)
source venv/Scripts/activate
# Windows (Command Prompt): venv\Scripts\activate
# Linux / macOS: source venv/bin/activate

pip install -r requirements.txt
```

Create `Backend/.env`:

```env
# Required
DATABASE_URL=your_postgresql_connection_string
SECRET_KEY=a_long_random_string
GOOGLE_API_KEY=your_gemini_key
GROQ_API_KEY=your_groq_key
TAVILY_API_KEY=your_tavily_key

# Optional: the related feature is limited without it
ONLINECOMPILER_API_KEY=your_onlinecompiler_key   # running code
CLOUDINARY_URL=your_cloudinary_url               # without it, uploads stay on local disk
APIFY_TOKEN=your_apify_token                     # Naukri jobs
Serp_API_Key=your_serpapi_key                    # web job results
```

Start it. The database tables are created on first run.

```bash
python -m uvicorn main:app --reload
```

### 3. Frontend

In a second terminal, from the project root, create `.env`:

```env
VITE_API_BASE_URL=http://localhost:8000
```

Then:

```bash
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173).

> Never commit `.env` files. Use a separate database (for example a Neon branch) for local testing.

### 4. Tests

From the `Backend` folder. No database or API keys are needed.

```bash
python -m unittest discover tests
```

---

## ☁️ Deployment

- **Backend:** Render reads `render.yaml`. Add the backend variables above in the Render dashboard.
- **Frontend:** import the repository into Vercel and set `VITE_API_BASE_URL` to your backend URL.
- **Database:** Neon. Keep it in the same region as the backend.

---

## ⚠️ Current limitations

- Interview sessions and rate limits are held in memory, so a server restart resets them
- Interview results are not saved after you leave the page
- There is no password reset yet
- Code you run is sent to a third-party sandbox
- The interview coding screen is designed for laptops and desktops

---

## 📸 Screenshots

| Dashboard | Resume analysis |
|---|---|
| ![Dashboard](assets/dashboard.jpeg) | ![Resume analysis](assets/resume_analyse.jpeg) |
| **Resume insights** | **Resume builder** |
| ![Resume insights](assets/resume_insights.jpeg) | ![Resume builder](assets/resume_editor.jpeg) |
| **Roadmap** | **Interview** |
| ![Roadmap](assets/roadmap.jpeg) | ![Interview](assets/interview.jpeg) |
| **Job search** | **Profile** |
| ![Job search](assets/findjobs.jpeg) | ![Profile](assets/profile.jpeg) |
| **Messages** | **Feed** |
| ![Messages](assets/message.jpeg) | ![Feed](assets/feed.jpeg) |

---

## 📁 Project structure

```
Elevate-AI/
├── Backend/
│   ├── main.py              # API routes and database setup
│   ├── auth.py              # signup, login, rate limits
│   ├── db.py                # database connection pool
│   ├── interview_ai.py      # questions, scoring, speech, video
│   ├── code_runner.py       # code execution
│   ├── presence.py          # online status and privacy
│   ├── storage.py           # file storage
│   ├── chatbot.py, chatbot_service.py
│   ├── resume_analyse.py, Roadmap.py, web_scraping.py
│   └── agentic_workflow/    # resume builder agent
├── src/
│   ├── pages/
│   └── components/
├── assets/                  # screenshots
├── render.yaml
└── vercel.json
```

---

## 📊 Future improvements

- Password reset by email
- Chatbot replies that appear as they are written
- Rename and search past chats
- Real-time messages with WebSockets
- Saved interview history
- Mobile app

---

## 🤝 Contributing

Contributions are welcome. Fork the repository and open a pull request.

## 📄 License

Released under the [MIT License](LICENSE).

## 👤 Team

- **Aayush Thakur**: Frontend development, UI/UX
- **Shreyansh Kushwaha**: Backend development, authentication
- **Prateek Rastogi**: AI integration (chatbot, roadmap and more)
- **Rasika Kajale**: Database and creative direction
- **Ankit**: Cloud deployment, database migration (SQLite → PostgreSQL), DevOps
