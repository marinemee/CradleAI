"""Application configuration from environment variables"""
import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    """App settings - load from .env"""
    
    # App
    APP_NAME = "Cradle AI"
    DEBUG = os.getenv("DEBUG", "False") == "True"
    
    # Database
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./cradle_ai.db")
    
    # OpenAI API (GPT-5.6 vision + language, and Whisper for audio)
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    
    # File upload
    UPLOAD_DIR = os.getenv("UPLOAD_DIR", "./uploads")
    MAX_VIDEO_SIZE_MB = int(os.getenv("MAX_VIDEO_SIZE_MB", "500"))
    
    # CORS
    CORS_ORIGINS = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:8000,http://localhost:8001,http://localhost:5173",
    ).split(",")
    
    # Processing
    # Every Nth frame is analyzed. A full night recording is hours long, and
    # our wake-up/movement classification works on multi-second to
    # multi-minute windows, so per-frame granularity is unnecessary and
    # extremely expensive: at the old default of 2, a 30fps camera yielded
    # 15 analyzed frames/sec, each running dense optical flow, background
    # subtraction, and YOLO inference. 24 yields roughly 1 analyzed
    # frame/sec for typical 24-30fps camera footage, which is still far
    # finer than any of our detection thresholds require.
    FRAME_SAMPLE_RATE = int(os.getenv("FRAME_SAMPLE_RATE", "24"))
    ADULT_DETECTOR_MODEL = os.getenv("ADULT_DETECTOR_MODEL", "yolov8n.pt")
    ADULT_CONFIDENCE_THRESHOLD = float(os.getenv("ADULT_CONFIDENCE_THRESHOLD", "0.55"))
    ADULT_DETECTION_COOLDOWN_SECONDS = float(
        os.getenv("ADULT_DETECTION_COOLDOWN_SECONDS", "30")
    )
    
    def __post_init__(self):
        """Ensure upload directory exists"""
        os.makedirs(self.UPLOAD_DIR, exist_ok=True)

settings = Settings()
