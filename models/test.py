# models/test.py
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
import enum

from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Text, 
    ForeignKey, Float, Enum as SQLEnum, Index
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from core.database import Base

class TestResult(Base):
    """
    Results from financial literacy certification tests.
    Tracks test scores and certification status.
    """
    __tablename__ = "test_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    
    # Test results
    score = Column(Integer, nullable=False, comment="Test score (0-100)")
    max_possible_score = Column(Integer, default=100, comment="Maximum possible score")
    passing_score = Column(Integer, default=70, comment="Minimum score required to pass")
    certified = Column(Boolean, nullable=False, default=False, index=True)
    
    # Test metadata
    test_version = Column(String(20), nullable=True, comment="Version of test taken")
    test_type = Column(String(50), default="financial_literacy", comment="Type of test")
    question_count = Column(Integer, nullable=True, comment="Total questions in test")
    correct_answers = Column(Integer, nullable=True, comment="Number of correct answers")
    
    # Timing
    test_date = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    duration_seconds = Column(Integer, nullable=True, comment="Time taken to complete test")
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    
    # Detailed results
    answers = Column(JSONB, comment="User's answers to each question")
    question_scores = Column(JSONB, comment="Score breakdown by question")
    category_scores = Column(JSONB, comment="Score breakdown by category")
    
    # Certification details
    certificate_issued_at = Column(DateTime(timezone=True), nullable=True)
    certificate_number = Column(String(100), nullable=True, unique=True)
    
    # Retake information
    attempt_number = Column(Integer, default=1, comment="Attempt number for this user")
    previous_attempt_id = Column(Integer, ForeignKey("test_results.id"), nullable=True)
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)

    # Relationships
    member = relationship("Member", backref="test_results")
    previous_attempt = relationship("TestResult", remote_side=[id])

    # Indexes
    __table_args__ = (
        Index("idx_test_result_user_certified", user_id, certified),
        Index("idx_test_result_score_certified", score, certified),
        Index("idx_test_result_date_score", test_date, score),
        Index("idx_test_result_user_attempt", user_id, attempt_number),
    )

    def __repr__(self) -> str:
        return f"<TestResult(id={self.id}, user_id={self.user_id}, score={self.score}, certified={self.certified})>"

    @property
    def percentage_score(self) -> float:
        """Get score as percentage"""
        if self.max_possible_score == 0:
            return 0.0
        return (self.score / self.max_possible_score) * 100

    @property
    def passed(self) -> bool:
        """Check if user passed the test"""
        return self.score >= self.passing_score

    @property
    def grade_letter(self) -> str:
        """Get letter grade based on score"""
        percentage = self.percentage_score
        if percentage >= 90:
            return "A"
        elif percentage >= 80:
            return "B"
        elif percentage >= 70:
            return "C"
        elif percentage >= 60:
            return "D"
        else:
            return "F"

    @property
    def completion_time_minutes(self) -> Optional[float]:
        """Get completion time in minutes"""
        if not self.duration_seconds:
            return None
        return self.duration_seconds / 60

    def issue_certificate(self, certificate_number: str = None) -> None:
        """Issue certificate for passed test"""
        if self.passed and not self.certificate_issued_at:
            self.certificate_issued_at = func.now()
            if certificate_number:
                self.certificate_number = certificate_number
            else:
                # Generate certificate number based on user ID and timestamp
                timestamp = datetime.utcnow().strftime("%Y%m%d")
                self.certificate_number = f"MFB-CERT-{self.user_id}-{timestamp}-{self.id}"


class TestAttempt(Base):
    """
    Individual test attempts with eligibility tracking.
    Manages retake rules and attempt scheduling.
    """
    __tablename__ = "test_attempts"

    attempt_id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    
    # Attempt details
    attempt_date = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    score = Column(Integer, nullable=False, comment="Final score achieved")
    passed = Column(Boolean, nullable=False, comment="Whether this attempt passed")
    
    # Retake eligibility
    retake_eligible_date = Column(DateTime(timezone=True), nullable=False, comment="When user can retake")
    retake_count = Column(Integer, default=0, comment="Number of retakes for this user")
    
    # Test session tracking
    session_id = Column(String(100), nullable=True, comment="Unique session identifier")
    ip_address = Column(String(45), nullable=True, comment="IP address of attempt")
    user_agent = Column(Text, nullable=True, comment="Browser user agent")
    
    # Proctoring and security
    browser_events = Column(JSONB, comment="Browser events during test (tab switches, etc)")
    suspicious_activity = Column(Boolean, default=False, comment="Flag for suspicious behavior")
    proctor_notes = Column(Text, nullable=True, comment="Notes from automated proctoring")
    
    # Performance metrics
    time_per_question = Column(JSONB, comment="Time spent on each question")
    question_sequence = Column(JSONB, comment="Order in which questions were answered")
    
    # Timestamps
    started_at = Column(DateTime(timezone=True), nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)

    # Relationship
    member = relationship("Member", backref="test_attempts")

    # Indexes
    __table_args__ = (
        Index("idx_test_attempt_user_date", user_id, attempt_date),
        Index("idx_test_attempt_user_passed", user_id, passed),
        Index("idx_test_attempt_retake_eligible", user_id, retake_eligible_date),
        Index("idx_test_attempt_suspicious", suspicious_activity, created_at),
    )

    def __repr__(self) -> str:
        return f"<TestAttempt(id={self.attempt_id}, user_id={self.user_id}, score={self.score}, passed={self.passed})>"

    @property
    def can_retake_now(self) -> bool:
        """Check if user can retake test now"""
        return datetime.utcnow() >= self.retake_eligible_date

    @property
    def days_until_retake(self) -> int:
        """Get days remaining until retake is allowed"""
        if self.can_retake_now:
            return 0
        
        delta = self.retake_eligible_date - datetime.utcnow()
        return max(0, delta.days)

    @property
    def completion_time_minutes(self) -> Optional[float]:
        """Get test completion time in minutes"""
        if not self.started_at or not self.submitted_at:
            return None
        
        delta = self.submitted_at - self.started_at
        return delta.total_seconds() / 60

    def schedule_next_retake(self, waiting_days: int = 7) -> None:
        """Schedule when the next retake is allowed"""
        self.retake_eligible_date = datetime.utcnow() + timedelta(days=waiting_days)

    def flag_suspicious_activity(self, notes: str = None) -> None:
        """Flag this attempt for suspicious activity"""
        self.suspicious_activity = True
        if notes:
            self.proctor_notes = notes

    def add_browser_event(self, event_type: str, timestamp: datetime = None, data: Dict[str, Any] = None) -> None:
        """Add browser event to tracking"""
        if not timestamp:
            timestamp = datetime.utcnow()
        
        if not self.browser_events:
            self.browser_events = []
        
        event = {
            "type": event_type,
            "timestamp": timestamp.isoformat(),
            "data": data or {}
        }
        
        if isinstance(self.browser_events, list):
            self.browser_events.append(event)
        else:
            self.browser_events = [event]