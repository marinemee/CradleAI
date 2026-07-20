"""Application configuration from environment variables"""
import os
from pathlib import Path
from dotenv import load_dotenv

# Always load the backend's local configuration, regardless of the directory
# from which Uvicorn is started. Docker Compose still supplies environment vars.
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

class Settings:
    """App settings - load from .env"""
    
    # App
    APP_NAME = "Cradle AI"
    DEBUG = os.getenv("DEBUG", "False") == "True"
    
    # Database
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./cradle_ai.db")
    
    # Gemini API
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    
    # File upload
    UPLOAD_DIR = os.getenv("UPLOAD_DIR", "./uploads")
    MAX_VIDEO_SIZE_MB = int(os.getenv("MAX_VIDEO_SIZE_MB", "500"))
    
    # CORS
    CORS_ORIGINS = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:5173,http://127.0.0.1:5500,http://localhost:8001,http://127.0.0.1:8001",
    ).split(",")
    
    # Processing
    FRAME_SAMPLE_RATE = int(os.getenv("FRAME_SAMPLE_RATE", "15"))  # Every Nth frame
    ADULT_DETECTOR_MODEL = os.getenv("ADULT_DETECTOR_MODEL", "yolov8n.pt")
    ADULT_CONFIDENCE_THRESHOLD = float(os.getenv("ADULT_CONFIDENCE_THRESHOLD", "0.55"))
    ADULT_DETECTION_COOLDOWN_SECONDS = float(
        os.getenv("ADULT_DETECTION_COOLDOWN_SECONDS", "30")
    )
    ADULT_DETECTION_MAX_FRAMES = int(os.getenv("ADULT_DETECTION_MAX_FRAMES", "20"))
    
    def __post_init__(self):
        """Ensure upload directory exists"""
        os.makedirs(self.UPLOAD_DIR, exist_ok=True)

settings = Settings()
