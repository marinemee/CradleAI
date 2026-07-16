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
from app.services.gemini_analyzer import GeminiAnalyzer
from app.services.detection_engine import DetectionEngine
from app.services.adult_detector import AdultDetector
from app.config import settings
import os
import uuid
import base64
from pathlib import Path

import cv2

router = APIRouter(prefix="/api", tags=["analysis"])

# Only MP4 is accepted. Extend this set later if other formats are supported.
ALLOWED_EXTENSIONS = {".mp4"}
ALLOWED_CONTENT_TYPES = {"video/mp4"}
UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1MB per read, so we never buffer the whole file


@router.post("/upload", status_code=201)
async def upload_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """
    Upload an MP4 baby monitor video for analysis.
    Returns an analysis_id (== video_id) used to poll status and fetch results.
    """

    # ----- Validate filename -----
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    extension = Path(file.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{extension}'. Only .mp4 is accepted."
        )

    # ----- Validate declared content-type -----
    # Extension checks alone are spoofable; this is a cheap second signal.
    # (Real hardening would also sniff the file's magic bytes.)
    if file.content_type and file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported content-type '{file.content_type}'. Expected video/mp4."
        )

    # ----- Generate ID and destination path -----
    video_id = str(uuid.uuid4())
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    file_path = Path(settings.UPLOAD_DIR) / f"{video_id}{extension}"
    max_bytes = settings.MAX_VIDEO_SIZE_MB * 1024 * 1024

    # ----- Stream to disk, enforcing size limit as we go -----
    bytes_written = 0
    try:
        with open(file_path, "wb") as f:
            while chunk := await file.read(UPLOAD_CHUNK_SIZE):
                bytes_written += len(chunk)
                if bytes_written > max_bytes:
                    f.close()
                    os.remove(file_path)
                    raise HTTPException(
                        status_code=413,
                        detail=f"File too large. Max: {settings.MAX_VIDEO_SIZE_MB}MB"
                    )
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

    # ----- Create video record -----
    video = Video(
        id=video_id,
        filename=file.filename,
        file_path=str(file_path),
        processing_status="queued"
    )
    db.add(video)
    db.commit()
    db.refresh(video)

    # ----- Queue background processing -----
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
    """Get processing status of a video"""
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
        "processing": "Analyzing video frames with GPT-5.6",
        "completed": "Analysis complete",
        "error": video.error_message or "Processing failed",
    }

    response = UploadProgressResponse(
        video_id=video_id,
        filename=video.filename,
        status=video.processing_status,
        progress_percent=progress_by_status.get(video.processing_status, 0),
        current_step=current_step_by_status.get(video.processing_status, video.processing_status),
    )
    
    return response


@router.get("/analysis/{video_id}")
async def get_analysis(video_id: str, db: Session = Depends(get_db)):
    """Get completed analysis for a video"""
    analysis = db.query(Analysis).filter(Analysis.video_id == video_id).first()
    
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")
    
    timeline_items = analysis.events or []
    
    return VideoAnalysisResponse(
        video_id=video_id,
        status="completed",
        timeline=timeline_items,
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


@router.get("/alert-rules")
async def get_alert_rules(db: Session = Depends(get_db)):
    """Get current alert rules"""
    rules = db.query(AlertRule).all()
    
    return {
        "rules": [
            {
                "rule_type": rule.rule_type,
                "enabled": rule.enabled,
                "threshold": rule.threshold,
                "description": rule.description
            }
            for rule in rules
        ]
    }


@router.post("/alert-rules")
async def update_alert_rules(
    update: AlertRulesUpdate,
    db: Session = Depends(get_db)
):
    """Update alert rules"""
    
    # Clear and rebuild
    db.query(AlertRule).delete()
    
    for rule_data in update.rules:
        rule = AlertRule(
            rule_type=rule_data.rule_type,
            enabled=rule_data.enabled,
            threshold=rule_data.threshold,
            description=rule_data.description
        )
        db.add(rule)
    
    db.commit()
    
    return {"status": "ok", "message": "Alert rules updated"}


@router.get("/videos")
async def list_videos(db: Session = Depends(get_db)):
    """List all uploaded videos"""
    videos = db.query(Video).order_by(Video.upload_date.desc()).all()
    
    return {
        "videos": [
            {
                "video_id": v.id,
                "filename": v.filename,
                "upload_date": v.upload_date.isoformat() if v.upload_date else None,
                "status": v.processing_status
            }
            for v in videos
        ]
    }


# ===== Background Task =====

async def process_video_task(video_id: str, file_path: str):
    """Background task to process video (runs after upload)"""

    db = SessionLocal()
    video = None
    try:
        # Update status
        video = db.query(Video).filter(Video.id == video_id).first()
        if not video:
            raise ValueError(f"Video record not found: {video_id}")
        video.processing_status = "processing"
        db.commit()
        
        # Initialize services
        video_processor = VideoProcessor(frame_sample_rate=settings.FRAME_SAMPLE_RATE)
        gemini_analyzer = GeminiAnalyzer(api_key=settings.GEMINI_API_KEY)
        adult_detector = AdultDetector(
            model_path=settings.ADULT_DETECTOR_MODEL,
            confidence_threshold=settings.ADULT_CONFIDENCE_THRESHOLD,
            cooldown_seconds=settings.ADULT_DETECTION_COOLDOWN_SECONDS,
        )
        detection_engine = DetectionEngine()
        
        # Get video duration
        duration = video_processor.get_video_duration(file_path)
        video.duration_seconds = duration
        db.commit()
        
        # Extract frames
        frames, fps = video_processor.extract_frames(file_path)
        
        # Detect movement in frames
        movement_events = video_processor.detect_movement(frames, fps) if fps > 0 else []
        adult_events = adult_detector.detect_adults(
            frames,
            fps,
            frame_sample_rate=settings.FRAME_SAMPLE_RATE,
        )

        # GPT vision supplements YOLO with crying/sleep context.
        frame_images = encode_frames_for_vision(frames)
        if frames and not frame_images:
            raise ValueError("Could not encode extracted video frames")
        gemini_events = gemini_analyzer.analyze_video_frames(
            frame_images,
            fps,
        )

        # Merge all events
        all_events = detection_engine.merge_events([
            movement_events,
            adult_events,
            gemini_events,
        ])
        
        # Calculate statistics
        stats = detection_engine.calculate_statistics(all_events)
        
        # Build timeline
        timeline = detection_engine.build_timeline(all_events)
        
        # Generate summary
        summary = gemini_analyzer.generate_summary(all_events, stats)
        
        # Calculate sleep quality
        sleep_quality = gemini_analyzer.calculate_sleep_quality(all_events, duration / 60)
        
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
            events=[item.model_dump() for item in timeline]
        )
        
        db.add(analysis)
        video.processing_status = "completed"
        db.commit()
        
    except Exception as error:
        db.rollback()
        failed_video = db.query(Video).filter(Video.id == video_id).first()
        if failed_video:
            failed_video.processing_status = "error"
            failed_video.error_message = str(error)
            db.commit()
        print(f"Error processing video {video_id}: {error}")
    finally:
        db.close()


def encode_frames_for_vision(frames, quality: int = 80):
    """Encode sampled OpenCV frames for the end-to-end analysis task."""
    encoded_frames = []
    encode_params = [cv2.IMWRITE_JPEG_QUALITY, quality]
    for frame in frames:
        success, buffer = cv2.imencode(".jpg", frame, encode_params)
        if success:
            encoded_frames.append(base64.b64encode(buffer).decode("ascii"))
    return encoded_frames
