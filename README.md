# **Cradle AI** — Baby Monitor AI Analysis Platform

A hackathon project that analyzes nursery video footage to detect crying, movement, adult presence, and generates AI-powered summaries of baby sleep patterns.

> **Built for [OpenAI Build Week](https://openai.devpost.com/)** — track: *Apps for Your Life*.
> Powered by **OpenAI GPT-5.6** (vision + language) and built with **Codex**.

---

## 🚀 Quick Start

### Backend (FastAPI)

```bash
cd backend
chmod +x run.sh
./run.sh

# Or manually:
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python app/main.py
```

Server runs at `http://localhost:8000`

### Frontend (HTML/CSS/JS)

```bash
cd frontend
python -m http.server 8001
```

Visit `http://localhost:8001`

---

## 📋 Architecture

### Clean REST Boundary

```
┌──────────────────────────────────┐
│     Frontend (HTML/CSS/JS)       │
│   - Starfield night sky          │
│   - Drag-drop upload UI          │
│   - Results dashboard            │
└──────────────┬────────────────────┘
               │ HTTP REST + CORS
               ↓
┌──────────────────────────────────┐
│   Backend (FastAPI + Python)     │
│   - /api/upload                  │
│   - /api/analysis/{id}           │
│   - /api/alert-rules             │
└──────────────┬────────────────────┘
               │
     ┌─────────┼─────────┐
     ↓         ↓         ↓
  Video   Audio      OpenAI
  Proc.   Anal.      GPT-5.6
  (OpenCV) (Whisper) (Vision+LLM)
```

---

## 🎨 Color Palette (Night Theme)

- **Primary Night**: `#060B1A`, `#0B1330`, `#121C43`
- **Sky Blues**: `#6FA8DC`, `#A9D8F5`
- **Baby Blue**: `#E4F3FC`
- **Accents**:
  - Crying: `#F5B8C4`
  - Movement: `#C9B6F2`
  - Adult: `#8FE3C0`
  - Sleep: `#6FA8DC`

---

## 📦 Project Structure

```
cradleAI/
├── backend/
│   ├── app/
│   │   ├── main.py           # FastAPI entry
│   │   ├── config.py         # Settings
│   │   ├── api/
│   │   │   └── routes.py     # API endpoints
│   │   ├── services/
│   │   │   ├── video_processor.py      # OpenCV
│   │   │   ├── audio_analyzer.py       # Whisper
│   │   │   ├── openai_analyzer.py      # OpenAI GPT-5.6
│   │   │   └── detection_engine.py     # Event logic
│   │   ├── models/
│   │   │   ├── schemas.py        # Pydantic models
│   │   │   └── db/
│   │   │       ├── db.py         # SQLite
│   │   │       └── models.py     # SQLAlchemy
│   ├── requirements.txt
│   ├── .env.example
│   └── run.sh
├── frontend/
│   ├── index.html
│   ├── css/
│   │   └── main.css          # All styles
│   └── js/
│       ├── api.js            # Backend calls
│       ├── ui.js             # Interactions
│       └── starfield.js      # Animations
├── docs/
│   ├── SETUP.md
│   ├── API.md
│   └── FEATURES.md
├── README.md
└── .gitignore
```

---

## ✨ MVP Features

- ✅ **Video Upload** — Drag & drop interface with progress tracking
- ✅ **Crying Detection** — Audio pitch/energy/timbre analysis, plus GPT-5.6 vision cues
- ✅ **Movement Detection** — OpenCV frame analysis
- ✅ **Adult Detection** — YOLOv8 person detection, plus GPT-5.6 vision
- ✅ **Timeline Generation** — Chronological event list
- 🔄 **AI Summary** — summary generation is still pending
- ✅ **Sleep Quality Score** — 0-100 calculated from events
- ✅ **Alert Rules** — Configurable thresholds
- ✅ **Beautiful UI** — Night theme with starfield animation, staged upload/processing/dashboard flow

---

## 🔑 Environment Variables (.env)

```bash
OPENAI_API_KEY=your_key   # GPT-5.6 (vision + language) + Whisper
DATABASE_URL=sqlite:///cradle_ai.db
UPLOAD_DIR=./uploads
MAX_VIDEO_SIZE_MB=500
CORS_ORIGINS=http://localhost:3000,http://localhost:8000,http://localhost:8001,http://localhost:5173
```

---

## 💾 Database

**SQLite** with 3 tables:

1. **Videos** — Upload metadata
2. **Analyses** — Detected events + summary
3. **AlertRules** — User configuration

---

## 🚀 Deployment

### Backend → Render

```bash
# requirements.txt already set up
# Set env vars on Render dashboard
# Push to main → auto-deploys
```

### Frontend → Vercel

```bash
# Static HTML/CSS/JS → zero config
# Just update API_BASE to your backend URL
```

---

## 📚 Documentation

- [API Reference](docs/API.md)
- [Setup Guide](docs/SETUP.md)
- [Features & Design](docs/FEATURES.md)

---

## 🎯 Next Steps (Post-MVP)

- [ ] Video player with timeline scrubbing
- [ ] PDF export of reports
- [ ] Multi-night comparison
- [ ] Parent notifications (email/SMS)
- [ ] Mobile app (React Native)
- [ ] Sleep coaching recommendations

---

## 🤝 How we built this with Codex + GPT-5.6

> **Required for judging — please complete the placeholders below with your real details before submitting.**

**Codex Session ID:** `<!-- TODO: paste your /feedback Codex Session ID for the thread where core functionality was built -->`

We used **OpenAI Codex** as our primary development partner and **GPT-5.6** as the product's AI engine:

- **Where Codex accelerated us:** `<!-- TODO: e.g. scaffolding the FastAPI routes, writing the event schema + tests, wiring the frontend upload flow to the API -->`
- **Key decisions we made (not Codex):** `<!-- TODO: e.g. the standard event schema, night-timeline UX, the sleep-quality scoring model, the OpenAI-only architecture -->`
- **How GPT-5.6 contributes to the product:** GPT-5.6 vision analyzes sampled nursery frames and returns structured, confidence-scored events for adult presence, visible crying cues, and sleep state (`app/services/openai_analyzer.py`). These vision cues run alongside dedicated detectors — OpenCV frame-diff for movement, YOLOv8 for adult presence, and audio pitch/energy/timbre analysis for crying — merged into one timeline (`app/services/detection_engine.py`). The natural-language night summary remains tracked integration work before submission.

---

## 🏆 Built For

**[OpenAI Build Week](https://openai.devpost.com/)** — track: *Apps for Your Life*  
**Submission deadline**: July 21, 2026, 5:00 PM PT  
**Team** (3 members): `<!-- TODO: Member 1 (Representative — registers & submits on Devpost), Member 2, Member 3 -->`

---

## 📄 License

MIT — Go build something amazing! 🌙
