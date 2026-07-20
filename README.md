# **Cradle AI** — Baby Monitor AI Analysis Platform

A hackathon project that analyzes nursery video footage to detect crying, movement, adult presence, and generates AI-powered summaries of baby sleep patterns.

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
  Video   Audio      Gemini
  Proc.   Anal.       API
  (OpenCV) (Acoustic) (Vision+LLM)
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
│   │   │   ├── audio_analyzer.py       # Acoustic cry likelihood
│   │   │   ├── gemini_analyzer.py      # Gemini API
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
- ✅ **Crying Detection** — Audio acoustic cry-likelihood analysis
- ✅ **Movement Detection** — OpenCV movement episode analysis
- ✅ **Adult Detection** — YOLO person detection for caregiver context
- ✅ **Timeline Generation** — Chronological event list
- ✅ **AI Summary** — Gemini-generated natural language insights
- ✅ **Sleep Quality Score** — 0-100 calculated from events
- ✅ **Alert Rules** — Configurable thresholds
- ✅ **Beautiful UI** — Night theme with starfield animation

---

## 🔑 Environment Variables (.env)

```bash
GEMINI_API_KEY=your_key
DATABASE_URL=sqlite:///cradle_ai.db
UPLOAD_DIR=./uploads
MAX_VIDEO_SIZE_MB=500
CORS_ORIGINS=http://localhost:3000,http://localhost:8000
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

## 🏆 Built For

**DevPost Hackathon** — AI for Good track  
**Timeline**: 6 days  
**Team**: [Your names]

---

## 📄 License

MIT — Go build something amazing! 🌙
