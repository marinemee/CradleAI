"""API routes - main endpoints"""
from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, BackgroundTasks
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.database.db import get_db
from app.database.models import Video, Analysis, AlertRule
from app.models.schemas import (
    VideoAnalysisRequest, VideoAnalysisResponse, AlertRulesUpdate,
    UploadProgressResponse, SleepStatistics
)
from app.services.video_processor import VideoProcessor
from app.services.audio_analyzer import AudioAnalyzer
from app.services.openai_analyzer import OpenAIAnalyzer   # ← Changed
from app.services.detection_engine import DetectionEngine
from app.config import settings
import os
import uuid
from pathlib import Path

router = APIRouter(prefix="/api", tags=["analysis"])


@router.post("/upload")
async def upload_video(
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = BackgroundTasks(),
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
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
    background_tasks.add_task(process_video_task, video_id, str(file_path), db)
    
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
    
    response = UploadProgressResponse(
        video_id=video_id,
        filename=video.filename,
        status=video.processing_status,
        progress_percent=0 if video.processing_status == "queued" else 100 if video.processing_status == "completed" else 50,
        current_step=video.processing_status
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

async def process_video_task(video_id: str, file_path: str, db: Session):
    """Background task to process video (runs after upload)"""
    
    try:
        # Update status
        video = db.query(Video).filter(Video.id == video_id).first()
        video.processing_status = "processing"
        db.commit()
        
        # Initialize services
        video_processor = VideoProcessor(frame_sample_rate=settings.FRAME_SAMPLE_RATE)
        openai_analyzer = OpenAIAnalyzer(api_key=settings.OPENAI_API_KEY)   # ← Changed to OpenAI
        detection_engine = DetectionEngine()
        
        # Get video duration
        duration = video_processor.get_video_duration(file_path)
        video.duration_seconds = duration
        db.commit()
        
        # Extract frames
        result = video_processor.extract_frames(file_path)   # Better: use full result
        frames = result.frames
        fps = result.fps
        
        # Detect movement in frames
        movement_events = video_processor.detect_movement(result)   # Pass result object
        
        # Use OpenAI Analyzer for vision analysis
        frame_base64_list = video_processor.get_base64_frames_for_ai(result)  # Need this method
        openai_events = openai_analyzer.analyze_video_frames(frame_base64_list, fps)
        
        # Merge all events
        all_events = detection_engine.merge_events([movement_events, openai_events])
        
        # Calculate statistics
        stats = detection_engine.calculate_statistics(all_events)
        
        # Build timeline
        timeline = detection_engine.build_timeline(all_events)
        
        # Generate summary + sleep quality using OpenAI
        summary = openai_analyzer.generate_summary(all_events, stats)
        sleep_quality = openai_analyzer.calculate_sleep_quality(all_events, duration / 60)
        
        # Save analysis to DB
        analysis = Analysis(
            video_id=video_id,
            sleep_quality_score=sleep_quality,
            total_sleep_minutes=stats.get("total_sleep_minutes", 0),
            crying_episodes=stats.get("crying_episodes", 0),
            crying_total_minutes=stats.get("crying_total_minutes", 0),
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