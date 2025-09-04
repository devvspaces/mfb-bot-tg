# models/analytics.py
from datetime import datetime
from typing import Optional, Dict, Any
import enum

from sqlalchemy import (
    Column, Integer, String, DateTime, Text, 
    ForeignKey, Float, Index
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from core.database import Base

class EventType(str, enum.Enum):
    """Enum for bot event types"""
    USER_JOIN = "user_join"
    USER_LEAVE = "user_leave"
    TEST_TAKEN = "test_taken"
    HELP_REQUEST = "help_request"
    MATCH_REQUEST = "match_request"
    PAYMENT_MADE = "payment_made"
    REFERRAL_SUCCESS = "referral_success"
    MESSAGE_SENT = "message_sent"
    COMMAND_USED = "command_used"
    ERROR_OCCURRED = "error_occurred"
    FEATURE_USED = "feature_used"

class BotAnalytics(Base):
    """
    Analytics and metrics for bot usage.
    Tracks user interactions and system performance.
    """
    __tablename__ = "bot_analytics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=True, index=True)
    
    # Event details
    event_type = Column(String(50), nullable=False, index=True)
    event_category = Column(String(50), nullable=True, comment="Category grouping for events")
    event_action = Column(String(100), nullable=True, comment="Specific action taken")
    event_label = Column(String(255), nullable=True, comment="Additional event description")
    
    # Context information
    chat_id = Column(String(50), nullable=True, comment="Telegram chat ID")
    chat_type = Column(String(20), nullable=True, comment="private/group/supergroup")
    command = Column(String(100), nullable=True, comment="Bot command used")
    
    # Session tracking
    session_id = Column(String(100), nullable=True, comment="User session identifier")
    user_agent = Column(Text, nullable=True, comment="User agent or client info")
    
    # Performance metrics
    response_time_ms = Column(Integer, nullable=True, comment="Response time in milliseconds")
    error_code = Column(String(50), nullable=True, comment="Error code if applicable")
    success = Column(String(10), default="true", comment="Whether action was successful")
    
    # Additional data
    event_metadata = Column(JSONB, comment="Additional event metadata")
    user_context = Column(JSONB, comment="User context at time of event")
    
    # Timestamps
    timestamp = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)

    # Relationship
    member = relationship("Member", backref="analytics_events")

    # Indexes
    __table_args__ = (
        Index("idx_analytics_event_type_timestamp", event_type, timestamp),
        Index("idx_analytics_user_event_type", user_id, event_type),
        Index("idx_analytics_command_timestamp", command, timestamp),
        Index("idx_analytics_success_timestamp", success, timestamp),
        Index("idx_analytics_error_code", error_code, timestamp),
    )

    def __repr__(self) -> str:
        return f"<BotAnalytics(id={self.id}, event_type='{self.event_type}', user_id={self.user_id})>"

    @classmethod
    def log_event(cls, event_type: str, user_id: int = None, **kwargs) -> 'BotAnalytics':
        """Create a new analytics event"""
        return cls(
            event_type=event_type,
            user_id=user_id,
            **kwargs
        )

    def add_metadata(self, key: str, value: Any) -> None:
        """Add metadata to the event"""
        if not self.event_metadata:
            self.event_metadata = {}
        self.event_metadata[key] = value


class UsageStats(Base):
    """
    Daily/weekly/monthly usage statistics.
    Aggregated metrics for reporting and insights.
    """
    __tablename__ = "usage_stats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Time period
    date = Column(DateTime(timezone=True), nullable=False, index=True)
    period_type = Column(String(20), default="daily", comment="daily/weekly/monthly")
    
    # User metrics
    active_users = Column(Integer, default=0, comment="Active users in period")
    new_users = Column(Integer, default=0, comment="New registrations")
    returning_users = Column(Integer, default=0, comment="Returning users")
    
    # Feature usage
    commands_used = Column(Integer, default=0, comment="Total commands executed")
    tests_taken = Column(Integer, default=0, comment="Tests taken")
    help_requests = Column(Integer, default=0, comment="Help requests made")
    match_requests = Column(Integer, default=0, comment="Buy/sell requests")
    payments_made = Column(Integer, default=0, comment="Payments processed")
    
    # Engagement metrics
    messages_sent = Column(Integer, default=0, comment="Messages sent to bot")
    avg_session_duration = Column(Float, nullable=True, comment="Average session duration in minutes")
    bounce_rate = Column(Float, nullable=True, comment="Percentage of single-interaction sessions")
    
    # Performance metrics
    avg_response_time = Column(Float, nullable=True, comment="Average response time in ms")
    error_rate = Column(Float, nullable=True, comment="Percentage of requests that errored")
    uptime_percentage = Column(Float, nullable=True, comment="Bot uptime percentage")
    
    # Detailed breakdowns
    feature_usage = Column(JSONB, comment="Detailed feature usage breakdown")
    user_segments = Column(JSONB, comment="User segment analysis")
    geographic_data = Column(JSONB, comment="Geographic usage data")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Indexes
    __table_args__ = (
        Index("idx_usage_stats_date_period", date, period_type),
        Index("idx_usage_stats_created", created_at),
    )

    def __repr__(self) -> str:
        return f"<UsageStats(id={self.id}, date='{self.date.date()}', period='{self.period_type}', active_users={self.active_users})>"

    def calculate_engagement_score(self) -> float:
        """Calculate overall engagement score"""
        if not self.active_users or self.active_users == 0:
            return 0.0
        
        # Weight different metrics
        command_score = min((self.commands_used / self.active_users) / 10, 1.0) * 30
        feature_score = (
            (self.tests_taken + self.help_requests + self.match_requests) 
            / self.active_users
        ) * 20
        retention_score = (self.returning_users / self.active_users) * 30
        session_score = min((self.avg_session_duration or 0) / 30, 1.0) * 20
        
        return min(100, command_score + feature_score + retention_score + session_score)


class SystemLog(Base):
    """
    System logs for debugging and monitoring.
    Tracks system events, errors, and operational metrics.
    """
    __tablename__ = "system_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Log details
    level = Column(String(20), nullable=False, index=True, comment="DEBUG/INFO/WARNING/ERROR/CRITICAL")
    message = Column(Text, nullable=False, comment="Log message")
    logger_name = Column(String(100), nullable=True, comment="Logger that created this entry")
    
    # Context
    module = Column(String(100), nullable=True, comment="Python module that generated log")
    function = Column(String(100), nullable=True, comment="Function that generated log")
    line_number = Column(Integer, nullable=True, comment="Line number in source")
    
    # Request context
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=True)
    chat_id = Column(String(50), nullable=True, comment="Telegram chat ID")
    message_id = Column(String(50), nullable=True, comment="Telegram message ID")
    
    # Error details
    exception_type = Column(String(100), nullable=True, comment="Exception class name")
    exception_message = Column(Text, nullable=True, comment="Exception message")
    stack_trace = Column(Text, nullable=True, comment="Full stack trace")
    
    # Additional data
    extra_data = Column(JSONB, comment="Additional log data")
    
    # Performance tracking
    execution_time_ms = Column(Integer, nullable=True, comment="Function execution time")
    memory_usage_mb = Column(Float, nullable=True, comment="Memory usage in MB")
    
    # Timestamps
    timestamp = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)

    # Relationship
    member = relationship("Member", backref="system_logs")

    # Indexes
    __table_args__ = (
        Index("idx_system_log_level_timestamp", level, timestamp),
        Index("idx_system_log_module_timestamp", module, timestamp),
        Index("idx_system_log_user_timestamp", user_id, timestamp),
        Index("idx_system_log_exception_type", exception_type, timestamp),
    )

    def __repr__(self) -> str:
        return f"<SystemLog(id={self.id}, level='{self.level}', message='{self.message[:50]}...')>"

    @property
    def is_error(self) -> bool:
        """Check if this is an error log"""
        return self.level in ["ERROR", "CRITICAL"]

    @property
    def is_warning_or_above(self) -> bool:
        """Check if this is warning level or above"""
        return self.level in ["WARNING", "ERROR", "CRITICAL"]

    @classmethod
    def log_error(cls, message: str, exception: Exception = None, **kwargs) -> 'SystemLog':
        """Create an error log entry"""
        log_data = {
            "level": "ERROR",
            "message": message,
            **kwargs
        }
        
        if exception:
            log_data.update({
                "exception_type": type(exception).__name__,
                "exception_message": str(exception),
                "stack_trace": str(exception.__traceback__) if exception.__traceback__ else None
            })
        
        return cls(**log_data)

    @classmethod
    def log_info(cls, message: str, **kwargs) -> 'SystemLog':
        """Create an info log entry"""
        return cls(
            level="INFO",
            message=message,
            **kwargs
        )