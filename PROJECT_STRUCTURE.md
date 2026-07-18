# Cradle AI — Complete Project Structure

```
cradleAI/
│
├── 📂 backend/                           # FastAPI server (Python)
│   ├── 📂 app/
│   │   ├── main.py                      # FastAPI app entry point
│   │   ├── config.py                    # Settings from .env
│   │   │
│   │   ├── 📂 api/
│   │   │   ├── __init__.py
│   │   │   └── routes.py                # All API endpoints (/api/upload, /api/analysis, etc.)
│   │   │
│   │   ├── 📂 services/
│   │   │   ├── __init__.py
│   │   │   ├── video_processor.py       # OpenCV — extract frames, detect movement
│   │   │   ├── adult_detector.py        # YOLOv8 — person/adult presence
│   │   │   ├── audio_analyzer.py        # librosa — pitch/energy/timbre crying detection
│   │   │   ├── openai_analyzer.py       # GPT-5.6 — vision + LLM
│   │   │   └── detection_engine.py      # Merge events, build timeline, calculate stats
│   │   │
│   │   ├── 📂 models/
│   │   │   ├── __init__.py
│   │   │   └── schemas.py               # Pydantic models (request/response)
│   │   │
│   │   └── 📂 database/
│   │       ├── __init__.py
│   │       ├── db.py                    # SQLAlchemy setup + session factory
│   │       └── models.py                # SQLAlchemy ORM models (Video, Analysis, AlertRule)
│   │
│   ├── requirements.txt                  # Python dependencies (FastAPI, OpenCV, librosa, etc.)
│   ├── .env.example                     # Example env file (copy to .env)
│   ├── .env                             # (Gitignored) Your API keys
│   ├── Dockerfile                       # Docker container definition
│   ├── run.sh                           # Setup script
│   └── cradle_ai.db                     # (Gitignored) SQLite database
│
├── 📂 frontend/                          # HTML/CSS/JS frontend
│   ├── index.html                       # Main dashboard page
│   │
│   ├── 📂 css/
│   │   └── main.css                     # All styles (night theme + starfield)
│   │
│   ├── 📂 js/
│   │   ├── api.js                       # API client (calls FastAPI)
│   │   ├── ui.js                        # UI interactions (drag-drop, polling, updates)
│   │   └── starfield.js                 # Shooting stars animation
│   │
│   ├── 📂 assets/
│   │   └── (for future: fonts, icons, images)
│   │
│   └── README.md                        # Frontend info
│
├── 📂 docs/                              # Documentation
│   ├── API.md                           # API reference (all endpoints)
│   ├── SETUP.md                         # Step-by-step setup guide
│   ├── FEATURES.md                      # Feature breakdown + design system
│   └── STRUCTURE.md                     # (this file)
│
├── 📂 uploads/                          # (Gitignored) Uploaded videos
│
├── README.md                            # Main project overview
├── .gitignore                           # Git ignore rules
├── docker-compose.yml                   # Docker compose (optional)
├── quickstart.sh                        # Quick setup script
└── PROJECT_STRUCTURE.md                 # (this file)
```

## 🔗 Data Flow

```
User (Browser)
    ↓
Frontend (HTML/CSS/JS)
    ├─ Dropzone for video
    ├─ API calls to backend
    └─ Display results (starfield UI)
    ↓
Backend (FastAPI)
    ├─ /api/upload → Save file → Queue processing
    ├─ /api/upload/{id}/status → Poll for progress
    ├─ /api/analysis/{id} → Get results
    └─ /api/alert-rules → Manage rules
    ↓
Processing Pipeline
    ├─ Video Processor (OpenCV)
    │   └─ Extract frames → Detect movement
    ├─ Adult Detector (YOLOv8)
    │   └─ Detect person presence in sampled frames
    ├─ Audio Analyzer (librosa)
    │   └─ Extract audio → Detect crying (pitch/energy/timbre)
    ├─ OpenAI Analyzer (GPT-5.6)
    │   ├─ Vision → Detect crying, adult, sleep (complementary signal)
    │   ├─ LLM → Generate summary
    │   └─ Calculate score
    └─ Detection Engine
        ├─ Merge events
        ├─ Calculate statistics
        └─ Build timeline
    ↓
Database (SQLite)
    ├─ Videos table → Upload metadata
    ├─ Analyses table → Results
    └─ AlertRules table → User config
    ↓
Results returned to Frontend
    ├─ Timeline (JSON)
    ├─ Summary (text)
    ├─ Stats (numbers)
    └─ Sleep score (0-100)
```

## 🚀 Quick Run

1. **Backend**:
   ```bash
   cd backend
   source venv/bin/activate
   python app/main.py
   ```
   Visit: `http://localhost:8000/docs` (Swagger UI)

2. **Frontend**:
   ```bash
   cd frontend
   python -m http.server 8001
   ```
   Visit: `http://localhost:8001`

3. **Environment**:
   - Add API keys to `backend/.env`
   - Check `backend/requirements.txt` for dependencies

## 📦 Key Technologies

| Layer | Technology | Purpose |
|-------|-----------|---------|
| **Frontend** | HTML5, CSS3, Vanilla JS | Beautiful UI with starfield theme |
| **Backend Server** | FastAPI + Uvicorn | High-performance REST API |
| **Video Processing** | OpenCV | Frame extraction, movement detection |
| **Adult Detection** | YOLOv8 (ultralytics) | Person presence in sampled frames |
| **Audio Analysis** | librosa | Pitch/energy/timbre crying detection |
| **AI/ML** | OpenAI GPT-5.6 | Multi-modal vision + language (complementary signal) |
| **Database** | SQLite | Event storage, user config |
| **Deployment** | Render (backend), Vercel (frontend) | Hosting |

## 🔐 Environment Variables

```bash
# backend/.env example:
OPENAI_API_KEY=your_key_here
DATABASE_URL=sqlite:///./cradle_ai.db
UPLOAD_DIR=./uploads
MAX_VIDEO_SIZE_MB=500
CORS_ORIGINS=http://localhost:3000,http://localhost:8000
DEBUG=False
```

## 🎨 Design Color System

See `docs/FEATURES.md` for complete design specs.

**Night Palette:**
- Deep: `#060B1A` → `#121C43`
- Sky: `#35529E`, `#6FA8DC`
- Accents (events): Pink, Purple, Teal, Blue

## 📝 Development Notes

- **No authentication** in MVP (add JWT if scaling)
- **SQLite fine** for MVP (upgrade to PostgreSQL if production)
- **Background processing** done with async tasks
- **CORS enabled** for local dev (tighten for production)
- **No secrets in repo** (.env in .gitignore)

---

Happy coding! 🌙✨
