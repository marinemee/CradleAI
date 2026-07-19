"""API routes - main endpoints"""
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, BackgroundTasks
from sqlalchemy.orm import Session
from app.database.db import SessionLocal, get_db
from app.database.models import Video, Analysis, AlertRule
from app.models.schemas import (
    VideoAnalysisRequest, VideoAnalysisResponse, AlertRulesUpdate,
    UploadProgressResponse, SleepStatistics
)
from app.services.video_processor import VideoProcessor
from app.services.audio_analyzer import AudioAnalyzer
<<<<<<< Updated upstream
from app.services.openai_analyzer import OpenAIAnalyzer   # ← Changed
=======
from app.services.gemini_analyzer import GeminiAnalyzer
>>>>>>> Stashed changes
from app.services.detection_engine import DetectionEngine
from app.services.adult_detector import AdultDetector
from app.config import settings
import os
import uuid
import base64
from pathlib import Path

import cv2

router = APIRouter(prefix="/api", tags=["analysis"])

ALLOWED_EXTENSIONS = {".mp4"}
ALLOWED_CONTENT_TYPES = {"video/mp4"}
UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1MB


@router.post("/upload", status_code=201)
async def upload_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """Upload an MP4 baby monitor video for analysis."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")
    
    extension = Path(file.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{extension}'. Only .mp4 is accepted.")

    if file.content_type and file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail=f"Unsupported content-type '{file.content_type}'.")

    video_id = str(uuid.uuid4())
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    file_path = Path(settings.UPLOAD_DIR) / f"{video_id}{extension}"

    max_bytes = settings.MAX_VIDEO_SIZE_MB * 1024 * 1024
    bytes_written = 0

    try:
        with open(file_path, "wb") as f:
            while chunk := await file.read(UPLOAD_CHUNK_SIZE):
                bytes_written += len(chunk)
                if bytes_written > max_bytes:
                    f.close()
                    os.remove(file_path)
                    raise HTTPException(status_code=413, detail=f"File too large. Max: {settings.MAX_VIDEO_SIZE_MB}MB")
                f.write(chunk)
    except HTTPException:
        raise
    except Exception as error:
        if file_path.exists():
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Failed to save upload: {error}") from error

    if bytes_written == 0:
        os.remove(file_path)
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    video = Video(
        id=video_id,
        filename=file.filename,
        file_path=str(file_path),
        processing_status="queued"
    )
    db.add(video)
    db.commit()
    db.refresh(video)

    background_tasks.add_task(process_video_task, video_id, str(file_path))

    return {
        "video_id": video_id,
        "analysis_id": video_id,
        "status": "queued",
        "filename": file.filename,
        "size_bytes": bytes_written,
        "message": "Video queued for processing"
    }


@router.get("/upload/{video_id}/status")
async def get_upload_status(video_id: str, db: Session = Depends(get_db)):
    video = db.query(Video).filter(Video.id == video_id).first()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found")
    
    progress_by_status = {
        "queued": 0,
        "processing": 50,
        "completed": 100,
        "error": 100,
    }
    current_step_by_status = {
        "queued": "Waiting to process",
        "processing": "Analyzing video frames with Gemini",
        "completed": "Analysis complete",
        "error": video.error_message or "Processing failed",
    }

    return UploadProgressResponse(
        video_id=video_id,
        filename=video.filename,
        status=video.processing_status,
        progress_percent=progress_by_status.get(video.processing_status, 0),
        current_step=current_step_by_status.get(video.processing_status, video.processing_status),
    )


@router.get("/analysis/{video_id}")
async def get_analysis(video_id: str, db: Session = Depends(get_db)):
    analysis = db.query(Analysis).filter(Analysis.video_id == video_id).first()
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")

    return VideoAnalysisResponse(
        video_id=video_id,
        status="completed",
        timeline=analysis.events or [],
        summary=analysis.summary,
        stats={
            "total_sleep_minutes": analysis.total_sleep_minutes,
            "crying_episodes": analysis.crying_episodes,
            "crying_total_minutes": analysis.crying_total_minutes,
            "wake_ups": analysis.wake_ups,
            "caregiver_visits": analysis.caregiver_visits,
        },
        sleep_quality_score=analysis.sleep_quality_score
    )


# Other routes (alert rules, list videos) remain the same...
@router.get("/alert-rules")
async def get_alert_rules(db: Session = Depends(get_db)):
    rules = db.query(AlertRule).all()
    return {"rules": [{"rule_type": r.rule_type, "enabled": r.enabled, 
                       "threshold": r.threshold, "description": r.description} for r in rules]}


@router.post("/alert-rules")
async def update_alert_rules(update: AlertRulesUpdate, db: Session = Depends(get_db)):
    db.query(AlertRule).delete()
    for rule_data in update.rules:
        rule = AlertRule(**rule_data.dict())
        db.add(rule)
    db.commit()
    return {"status": "ok", "message": "Alert rules updated"}


@router.get("/videos")
async def list_videos(db: Session = Depends(get_db)):
    videos = db.query(Video).order_by(Video.upload_date.desc()).all()
    return {"videos": [{"video_id": v.id, "filename": v.filename, 
                        "upload_date": v.upload_date.isoformat() if v.upload_date else None,
                        "status": v.processing_status} for v in videos]}


# ==================== BACKGROUND TASK ====================

async def process_video_task(video_id: str, file_path: str):
    """Background task that processes the video after upload."""
    db = SessionLocal()
    try:
        video = db.query(Video).filter(Video.id == video_id).first()
        if not video:
            return

        video.processing_status = "processing"
        db.commit()

        # Initialize services
        video_processor = VideoProcessor(frame_sample_rate=settings.FRAME_SAMPLE_RATE)
<<<<<<< Updated upstream
        openai_analyzer = OpenAIAnalyzer(api_key=settings.OPENAI_API_KEY)   # ← Changed to OpenAI
=======
        audio_analyzer = AudioAnalyzer()
        gemini_analyzer = GeminiAnalyzer(api_key=settings.GEMINI_API_KEY)
        adult_detector = AdultDetector(
            model_path=settings.ADULT_DETECTOR_MODEL,
            confidence_threshold=settings.ADULT_CONFIDENCE_THRESHOLD,
            cooldown_seconds=settings.ADULT_DETECTION_COOLDOWN_SECONDS,
        )
>>>>>>> Stashed changes
        detection_engine = DetectionEngine()

        # Step 1: Get duration
        duration = video_processor.get_video_duration(file_path)
        video.duration_seconds = duration
        db.commit()

        # Crying is an audio-first event. If a clip has no usable audio track,
        # continue with the visual pipeline but do not infer crying from frames.
        audio_path = audio_analyzer.extract_audio(file_path)
        cry_events = audio_analyzer.detect_crying(audio_path)

        # Extract frames
        result = video_processor.extract_frames(file_path)   # Better: use full result
        frames = result.frames
        fps = result.fps
        
        # Detect movement in frames
        movement_events = video_processor.detect_movement(result)   # Pass result object
        try:
            adult_events = adult_detector.detect_adults(
                [frame.image for frame in result.frames],
                fps,
                frame_sample_rate=result.sample_rate,
            )
        except Exception as error:
            # Caregiver context enhances the narrative but is not required for
            # cry-likelihood analysis when a local YOLO model is unavailable.
            print(f"Adult detection skipped: {error}")
            adult_events = []
        
<<<<<<< Updated upstream
        # Use OpenAI Analyzer for vision analysis
=======
        # Gemini vision supplements local movement detection with sleep context.
>>>>>>> Stashed changes
        frame_base64_list = video_processor.get_base64_frames_for_ai(result)  # Need this method
        openai_events = openai_analyzer.analyze_video_frames(frame_base64_list, fps)
        
        # Merge all events
<<<<<<< Updated upstream
        all_events = detection_engine.merge_events([movement_events, openai_events])
=======
        all_events = detection_engine.merge_events([
            movement_events,
            cry_events,
            adult_events,
            gemini_events,
        ])
>>>>>>> Stashed changes
        
        # Calculate statistics
        stats = detection_engine.calculate_statistics(all_events)
        timeline = detection_engine.build_timeline(all_events)
        temporal_context = detection_engine.build_temporal_context(all_events)
        
<<<<<<< Updated upstream
        # Generate summary + sleep quality using OpenAI
        summary = openai_analyzer.generate_summary(all_events, stats)
        sleep_quality = openai_analyzer.calculate_sleep_quality(all_events, duration / 60)
=======
        # Generate summary + sleep quality using Gemini.
        summary = gemini_analyzer.generate_summary(all_events, stats, temporal_context)
        sleep_quality = gemini_analyzer.calculate_sleep_quality(all_events, duration / 60)
>>>>>>> Stashed changes
        
        # Save analysis to DB
        analysis = Analysis(
            video_id=video_id,
            sleep_quality_score=sleep_quality,
            total_sleep_minutes=stats.get("total_sleep_minutes", 0),
            crying_episodes=stats.get("crying_episodes", 0),
            crying_total_minutes=stats.get("total_crying_minutes", 0),
            wake_ups=stats.get("wake_ups", 0),
            caregiver_visits=stats.get("caregiver_visits", 0),
            summary=summary,
            events=[item.dict() for item in timeline]   # or item.model_dump() depending on Pydantic version
        )

        db.add(analysis)
        video.processing_status = "completed"
        db.commit()
        
    except Exception as e:
        video = db.query(Video).filter(Video.id == video_id).first()
        if video:
            video.processing_status = "error"
            video.error_message = str(e)
            db.commit()
        print(f"Error processing video {video_id}: {e}")
