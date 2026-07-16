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
from app.services.openai_analyzer import OpenAIAnalyzer
from app.services.detection_engine import DetectionEngine
from app.services.audio_analyzer import AudioAnalyzer
from app.config import settings
import os
import uuid
import base64
from pathlib import Path

import cv2

router = APIRouter(prefix="/api", tags=["analysis"])


@router.post("/upload")
async def upload_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    """
    Upload a baby monitor video for analysis
    Returns video_id for tracking progress
    """
    
    # Generate unique ID
    video_id = str(uuid.uuid4())
    
    # Validate file
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")
    
    if not file.filename.lower().endswith(('.mp4', '.mov', '.avi', '.mkv')):
        raise HTTPException(status_code=400, detail="Video format not supported")
    
    # Save to disk
    file_path = Path(settings.UPLOAD_DIR) / f"{video_id}_{file.filename}"
    os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
    
    try:
        content = await file.read()
        file_size_mb = len(content) / (1024 * 1024)
        
        if file_size_mb > settings.MAX_VIDEO_SIZE_MB:
            raise HTTPException(
                status_code=413,
                detail=f"File too large. Max: {settings.MAX_VIDEO_SIZE_MB}MB"
            )
        
        with open(file_path, "wb") as f:
            f.write(content)
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
    
    # Create video record
    video = Video(
        id=video_id,
        filename=file.filename,
        file_path=str(file_path),
        processing_status="queued"
    )
    db.add(video)
    db.commit()
    db.refresh(video)
    
    # Queue processing task
    background_tasks.add_task(process_video_task, video_id, str(file_path))
    
    return {
        "video_id": video_id,
        "status": "queued",
        "filename": file.filename,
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
        openai_analyzer = OpenAIAnalyzer(api_key=settings.OPENAI_API_KEY)
        audio_analyzer = AudioAnalyzer(openai_api_key=settings.OPENAI_API_KEY)
        detection_engine = DetectionEngine()
        
        # Get video duration
        duration = video_processor.get_video_duration(file_path)
        video.duration_seconds = duration
        db.commit()
        
        # Extract frames
        frames, fps = video_processor.extract_frames(file_path)
        
        # Movement detection: OpenCV frame-diff events.
        movement_events = video_processor.detect_movement(frames, fps) if fps > 0 else []

        # Adult detection: GPT vision events from sampled nursery frames.
        frame_images = encode_frames_for_vision(frames)
        if frames and not frame_images:
            raise ValueError("Could not encode extracted video frames")
        vision_events = openai_analyzer.analyze_video_frames(
            frame_images,
            fps,
            frame_interval=settings.FRAME_SAMPLE_RATE,
        )
        adult_events = [event for event in vision_events if event.event_type == "adult"]
        vision_cry_events = [event for event in vision_events if event.event_type == "cry"]
        supplemental_events = [
            event for event in vision_events
            if event.event_type not in {"adult", "cry"}
        ]

        # Crying detection: audio detector plus visible crying cues from vision.
        audio_path = audio_analyzer.extract_audio(file_path)
        audio_cry_events = audio_analyzer.detect_crying(audio_path) if audio_path else []
        crying_events = [*audio_cry_events, *vision_cry_events]

        # Merge detector outputs into one chronological event stream.
        all_events = detection_engine.merge_events([
            movement_events,
            adult_events,
            crying_events,
            supplemental_events,
        ])
        
        # Calculate statistics
        stats = detection_engine.calculate_statistics(all_events)
        
        # Build timeline
        timeline = detection_engine.build_timeline(all_events)
        
        # Generate summary
        summary = openai_analyzer.generate_summary(all_events, stats)
        
        # Calculate sleep quality
        sleep_quality = openai_analyzer.calculate_sleep_quality(all_events, duration / 60)
        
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
