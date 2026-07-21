"""API routes - main endpoints"""
import os
import uuid
from pathlib import Path

from fastapi import APIRouter, UploadFile, File, HTTPException, Depends, BackgroundTasks
from sqlalchemy.orm import Session

from app.database.db import SessionLocal, get_db
from app.database.models import Video, Analysis, AlertRule
from app.models.schemas import (
    AlertRulesUpdate,
    UploadProgressResponse,
    VideoAnalysisResponse,
)
from app.services.adult_detector import AdultDetector
from app.services.audio_analyzer import AudioAnalyzer
from app.services.detection_engine import DetectionEngine
from app.services.openai_analyzer import OpenAIAnalyzer
from app.services.sleep_interpreter import SleepInterpreter
from app.services.video_processor import VideoProcessor, get_recording_start_time
from app.config import settings

router = APIRouter(prefix="/api", tags=["analysis"])

ALLOWED_EXTENSIONS = {".mp4", ".mov"}
ALLOWED_CONTENT_TYPES = {"video/mp4", "video/quicktime"}
UPLOAD_CHUNK_SIZE = 1024 * 1024  # 1MB

PROGRESS_BY_STATUS = {
    "queued": 0,
    "processing": 50,
    "completed": 100,
    "error": 100,
}
CURRENT_STEP_BY_STATUS = {
    "queued": "Waiting to process",
    # Fallback only: process_video_task sets video.current_step to the real
    # pipeline stage almost immediately, so this is a brief safety net, not
    # what most polls will actually see.
    "processing": "Starting analysis",
    "completed": "Analysis complete",
}


@router.post("/upload", status_code=201)
async def upload_video(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Upload a baby monitor video for analysis. Streams to disk in chunks
    so large uploads don't have to be held in memory all at once."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    extension = Path(file.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{extension}'. Accepted: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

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
                    raise HTTPException(
                        status_code=413,
                        detail=f"File too large. Max: {settings.MAX_VIDEO_SIZE_MB}MB",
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

    video = Video(
        id=video_id,
        filename=file.filename,
        file_path=str(file_path),
        processing_status="queued",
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
        "message": "Video queued for processing",
    }


@router.get("/upload/{video_id}/status")
async def get_upload_status(video_id: str, db: Session = Depends(get_db)):
    """Get processing status of a video"""
    video = db.query(Video).filter(Video.id == video_id).first()

    if not video:
        raise HTTPException(status_code=404, detail="Video not found")

    if video.processing_status == "error" and video.error_message:
        current_step = video.error_message
    elif video.processing_status == "processing" and video.current_step:
        # Real per-video stage, set live as process_video_task runs.
        current_step = video.current_step
    else:
        current_step = CURRENT_STEP_BY_STATUS.get(video.processing_status, video.processing_status)

    if video.processing_status == "processing" and video.progress_percent:
        progress_percent = video.progress_percent
    else:
        progress_percent = PROGRESS_BY_STATUS.get(video.processing_status, 0)

    return UploadProgressResponse(
        video_id=video_id,
        filename=video.filename,
        status=video.processing_status,
        progress_percent=progress_percent,
        current_step=current_step,
    )


@router.get("/analysis/{video_id}")
async def get_analysis(video_id: str, db: Session = Depends(get_db)):
    """Get completed analysis for a video"""
    analysis = db.query(Analysis).filter(Analysis.video_id == video_id).first()

    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found")

    video = db.query(Video).filter(Video.id == video_id).first()

    return VideoAnalysisResponse(
        video_id=video_id,
        status="completed",
        filename=video.filename if video else None,
        upload_date=video.upload_date.isoformat() if video and video.upload_date else None,
        duration_seconds=video.duration_seconds if video else None,
        generated_at=analysis.created_at.isoformat() if analysis.created_at else None,
        timeline=analysis.events or [],
        summary=analysis.summary,
        key_insights=analysis.key_insights or [],
        stats={
            "total_sleep_minutes": analysis.total_sleep_minutes,
            "crying_episodes": analysis.crying_episodes,
            "crying_total_minutes": analysis.crying_total_minutes,
            "wake_ups": analysis.wake_ups,
            "caregiver_visits": analysis.caregiver_visits,
        },
        sleep_quality_score=analysis.sleep_quality_score,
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
                "description": rule.description,
            }
            for rule in rules
        ]
    }


@router.post("/alert-rules")
async def update_alert_rules(update: AlertRulesUpdate, db: Session = Depends(get_db)):
    """Update alert rules"""
    db.query(AlertRule).delete()

    for rule_data in update.rules:
        rule = AlertRule(
            rule_type=rule_data.rule_type,
            enabled=rule_data.enabled,
            threshold=rule_data.threshold,
            description=rule_data.description,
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
                "status": v.processing_status,
            }
            for v in videos
        ]
    }


# ===== Background Task =====

def process_video_task(video_id: str, file_path: str):
    """Background task to process video (runs after upload).

    Deliberately a sync function: Starlette runs sync background tasks in a
    threadpool, while an async one would run on the server's event loop and
    freeze every other request (including the frontend's status polls) for
    the entire duration of the heavy OpenCV/YOLO/librosa work below.

    Runs every available detector and merges their output into one
    timeline: OpenCV movement detection, YOLO adult presence, audio-based
    crying detection, and GPT-5.6 vision (adult/crying/sleep cues) as a
    complementary signal.
    """
    db = SessionLocal()
    video = None
    try:
        video = db.query(Video).filter(Video.id == video_id).first()
        if not video:
            raise ValueError(f"Video record not found: {video_id}")

        def set_progress(step: str, percent: int) -> None:
            video.current_step = step
            video.progress_percent = percent
            db.commit()

        video.processing_status = "processing"
        set_progress("Extracting audio and sampled frames", 10)

        video_processor = VideoProcessor(frame_sample_rate=settings.FRAME_SAMPLE_RATE)
        openai_analyzer = OpenAIAnalyzer(api_key=settings.OPENAI_API_KEY)
        audio_analyzer = AudioAnalyzer()
        adult_detector = AdultDetector(
            model_path=settings.ADULT_DETECTOR_MODEL,
            confidence_threshold=settings.ADULT_CONFIDENCE_THRESHOLD,
            cooldown_seconds=settings.ADULT_DETECTION_COOLDOWN_SECONDS,
        )
        detection_engine = DetectionEngine()

        # Extract sampled, timestamped frames once and reuse for every detector.
        result = video_processor.extract_frames(file_path)
        video.duration_seconds = result.duration_seconds
        db.commit()

        # Movement detection: OpenCV frame-diff events.
        set_progress("Analyzing movement (OpenCV optical flow)", 25)
        movement_events = video_processor.detect_movement(result)

        # Adult detection: YOLO person detection on the same sampled frames.
        set_progress("Detecting caregiver presence (YOLOv8)", 40)
        try:
            adult_events = adult_detector.detect_adults(
                [frame.image for frame in result.frames],
                fps=result.fps,
                frame_sample_rate=result.sample_rate,
            )
        except RuntimeError as error:
            # ultralytics not installed / model unavailable: degrade gracefully
            # rather than failing the whole analysis.
            print(f"Adult detection unavailable for {video_id}: {error}")
            adult_events = []

        # Crying detection: real audio-based pitch/energy/timbre analysis.
        set_progress("Analyzing audio for crying (librosa)", 55)
        audio_path = audio_analyzer.extract_audio(file_path)
        audio_cry_events = audio_analyzer.detect_crying(audio_path) if audio_path else []

        # GPT-5.6 vision: complementary crying/adult/sleep cues from frames.
        set_progress("Cross-checking frames with GPT-5.6 vision", 70)
        frame_images = video_processor.get_base64_frames_for_ai(result)
        vision_events = openai_analyzer.analyze_video_frames(
            frame_images,
            result.fps,
            frame_interval=result.sample_rate,
        )
        vision_cry_events = [event for event in vision_events if event.event_type == "cry"]
        vision_supplemental_events = [
            event for event in vision_events if event.event_type not in {"cry", "adult"}
        ]

        all_events = detection_engine.merge_events([
            movement_events,
            adult_events,
            audio_cry_events,
            vision_cry_events,
            vision_supplemental_events,
        ])

        # Interpret raw signals into a coherent story: caregiver visits,
        # wake-ups vs restlessness, cry episodes, sleep state, insights.
        set_progress("Interpreting sleep patterns", 85)
        interpretation = SleepInterpreter().interpret(
            all_events, result.duration_seconds
        )
        stats = interpretation.stats
        recording_start = get_recording_start_time(file_path)
        timeline = detection_engine.build_timeline(interpretation.timeline_events, recording_start)

        set_progress("Writing summary with GPT-5.6", 95)
        summary = openai_analyzer.generate_summary(
            interpretation.timeline_events, stats, insights=interpretation.insights
        )
        sleep_quality = openai_analyzer.calculate_sleep_quality(
            interpretation.timeline_events, result.duration_seconds / 60
        )

        analysis = Analysis(
            video_id=video_id,
            sleep_quality_score=sleep_quality,
            total_sleep_minutes=stats.get("total_sleep_minutes", 0),
            crying_episodes=stats.get("crying_episodes", 0),
            crying_total_minutes=stats.get("total_crying_minutes", 0),
            wake_ups=stats.get("wake_ups", 0),
            caregiver_visits=stats.get("caregiver_visits", 0),
            summary=summary,
            key_insights=interpretation.insights,
            events=[item.model_dump() for item in timeline],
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
