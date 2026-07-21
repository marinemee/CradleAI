"""SQLAlchemy database models"""
from sqlalchemy import Column, Integer, String, Float, DateTime, Boolean, JSON, Text
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime
import uuid

Base = declarative_base()


class Video(Base):
    """Uploaded video record"""
    __tablename__ = "videos"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    filename = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    duration_seconds = Column(Float, nullable=True)
    upload_date = Column(DateTime, default=datetime.utcnow)
    processing_status = Column(String, default="pending")  # pending, processing, completed, error
    error_message = Column(Text, nullable=True)
    current_step = Column(String, nullable=True)  # human-readable description of the current pipeline stage
    progress_percent = Column(Integer, nullable=True, default=0)
    

class Analysis(Base):
    """Completed analysis for a video"""
    __tablename__ = "analyses"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    video_id = Column(String, nullable=False, index=True)
    sleep_quality_score = Column(Integer, nullable=True)
    total_sleep_minutes = Column(Float, nullable=True)
    crying_episodes = Column(Integer, default=0)
    crying_total_minutes = Column(Float, default=0)
    wake_ups = Column(Integer, default=0)
    caregiver_visits = Column(Integer, default=0)
    summary = Column(Text, nullable=True)
    key_insights = Column(JSON, nullable=True)  # List of insights
    events = Column(JSON, nullable=True)  # Timeline events
    created_at = Column(DateTime, default=datetime.utcnow)


class AlertRule(Base):
    """User-configured alert rules"""
    __tablename__ = "alert_rules"
    
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    rule_type = Column(String, nullable=False)  # crying, movement, adult, awake_time
    enabled = Column(Boolean, default=True)
    threshold = Column(Float, nullable=True)  # Threshold value (seconds, count, etc.)
    description = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
