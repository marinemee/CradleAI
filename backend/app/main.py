"""Main FastAPI application"""
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.api.routes import router as api_router
from app.database.db import init_db
from app.services.adult_detector import AdultDetector

# Initialize database
init_db()

# Create app
app = FastAPI(
    title="Cradle AI",
    description="Baby monitor video analysis API",
    version="0.1.0"
)


@app.on_event("startup")
def _warm_up_adult_detection_model() -> None:
    """Load the YOLO model in the background as soon as the server boots.

    Loading weights plus the first inference's backend warmup costs tens
    of seconds. Without this, that cost landed inside the very first
    video's processing time instead of the server's own startup time.
    Run in a thread so a slow/missing model never blocks the server from
    accepting requests; adult_detector.py falls back to skipping adult
    detection for that video if it isn't ready yet or fails to load.
    """
    def _load():
        try:
            AdultDetector(model_path=settings.ADULT_DETECTOR_MODEL)._load_model()
        except Exception as error:
            print(f"Adult detection model warm-up skipped: {error}")

    threading.Thread(target=_load, daemon=True).start()

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API routes
app.include_router(api_router)


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "app": settings.APP_NAME,
        "version": "0.1.0",
        "status": "ok"
    }


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG
    )
