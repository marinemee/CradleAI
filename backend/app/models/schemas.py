"""Pydantic schemas for API requests/responses"""
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime

# ===== Request/Response Models =====

class EventDetection(BaseModel):
    """Single detected event in the video"""
    timestamp: float  # seconds from start
    event_type: str  # "cry", "movement", "adult", "sleep"
    confidence: float  # 0.0 to 1.0
    duration: Optional[float] = None  # seconds (for cry/sleep)
    details: Optional[str] = None
    # Optional richer signal metadata some detectors attach (audio_analyzer,
    # video_processor's episode scoring). Not all events set these; consumers
    # should treat every field here as advisory, not required.
    source: Optional[str] = None
    cry_likelihood: Optional[float] = None
    peak_likelihood: Optional[float] = None
    movement_intensity: Optional[float] = None
    peak_movement: Optional[float] = None
    wake_likelihood: Optional[float] = None
    baby_state: Optional[str] = None
    confidence_type: Optional[str] = None
    signal_quality: Optional[str] = None


class TimelineItem(BaseModel):
    """Timeline view of events"""
    time: str  # HH:MM formatted
    event_type: str
    label: str
    detail: str
    confidence: float
    badge_type: str
    source: Optional[str] = None
    movement_intensity: Optional[float] = None
    cry_likelihood: Optional[float] = None
    baby_state: Optional[str] = None


class VideoAnalysisRequest(BaseModel):
    """Request to analyze a video"""
    video_id: str
    filename: str


class VideoAnalysisResponse(BaseModel):
    """Response with analysis results"""
    video_id: str
    status: str  # "processing", "completed", "error"
    filename: Optional[str] = None
    upload_date: Optional[str] = None
    duration_seconds: Optional[float] = None
    generated_at: Optional[str] = None
    timeline: Optional[List[TimelineItem]] = None
    summary: Optional[str] = None
    key_insights: Optional[List[str]] = None
    stats: Optional[dict] = None
    sleep_quality_score: Optional[int] = None
    error: Optional[str] = None


class SleepStatistics(BaseModel):
    """Sleep statistics for a night"""
    total_sleep_time_minutes: float
    crying_episodes: int
    total_crying_minutes: float
    wake_ups: int
    caregiver_visits: int
    sleep_quality_score: int  # 0-100


class AIGenerated(BaseModel):
    """AI-generated insights"""
    summary: str
    sleep_quality_score: int
    key_insights: List[str]


class AlertRule(BaseModel):
    """Alert rule configuration"""
    rule_type: str  # "crying", "movement", "adult", "awake_time"
    enabled: bool
    threshold: Optional[float] = None  # e.g., seconds for crying
    description: str


class AlertRulesUpdate(BaseModel):
    """Update alert rules"""
    rules: List[AlertRule]


class UploadProgressResponse(BaseModel):
    """Progress of video upload and processing"""
    video_id: str
    filename: str
    status: str  # "uploading", "queued", "processing", "completed"
    progress_percent: int
    current_step: str
