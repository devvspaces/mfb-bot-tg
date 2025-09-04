# models/project.py
from datetime import datetime
from typing import Optional
import enum

from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Text, 
    ForeignKey, Numeric, Enum as SQLEnum, Index
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from core.database import Base

class ProjectStatus(str, enum.Enum):
    """Enum for project status"""
    PLANNING = "planning"
    ACTIVE = "active"
    COMPLETED = "completed"
    ON_HOLD = "on_hold"
    CANCELLED = "cancelled"

class ProjectPriority(str, enum.Enum):
    """Enum for project priority"""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class CommunityProject(Base):
    """
    Community-driven projects and initiatives.
    Tracks collaborative efforts and member contributions.
    """
    __tablename__ = "community_projects"

    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Project basics
    title = Column(String(255), nullable=False, comment="Project title")
    description = Column(Text, nullable=False, comment="Detailed project description")
    category = Column(String(100), nullable=True, comment="Project category")
    
    # Project leadership
    creator_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    lead_members = Column(JSONB, comment="Array of lead member IDs")
    
    # Status and priority
    status = Column(SQLEnum(ProjectStatus), default=ProjectStatus.PLANNING, nullable=False, index=True)
    priority = Column(SQLEnum(ProjectPriority), default=ProjectPriority.MEDIUM, nullable=False)
    
    # Timeline
    start_date = Column(DateTime(timezone=True), nullable=True)
    target_completion_date = Column(DateTime(timezone=True), nullable=True)
    actual_completion_date = Column(DateTime(timezone=True), nullable=True)
    
    # Participation
    required_participants = Column(Integer, nullable=True, comment="Minimum participants needed")
    max_participants = Column(Integer, nullable=True, comment="Maximum participants allowed")
    current_participants = Column(Integer, default=0, comment="Current number of participants")
    
    # Project resources
    budget_required = Column(Numeric(12, 2), nullable=True, comment="Budget required for project")
    budget_raised = Column(Numeric(12, 2), default=0, comment="Amount raised so far")
    currency = Column(String(10), default="USD", comment="Currency for budget")
    
    # Skills and requirements
    required_skills = Column(JSONB, comment="Required skills for participation")
    time_commitment = Column(String(100), nullable=True, comment="Expected time commitment")
    
    # Project deliverables
    deliverables = Column(JSONB, comment="Project deliverables and milestones")
    progress_percentage = Column(Integer, default=0, comment="Project completion percentage")
    
    # Collaboration details
    communication_channel = Column(String(255), nullable=True, comment="Telegram group/channel for project")
    project_files = Column(JSONB, comment="Links to project files and resources")
    meeting_schedule = Column(JSONB, comment="Regular meeting schedule")
    
    # Tags and visibility
    tags = Column(JSONB, comment="Project tags for searching")
    is_public = Column(Boolean, default=True, comment="Whether project is visible to all members")
    is_featured = Column(Boolean, default=False, comment="Whether project is featured")
    
    # Impact metrics
    expected_impact = Column(Text, nullable=True, comment="Expected community impact")
    actual_impact = Column(Text, nullable=True, comment="Documented actual impact")
    success_metrics = Column(JSONB, comment="Metrics to measure success")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    creator = relationship("Member", backref="created_projects")

    # Indexes
    __table_args__ = (
        Index("idx_project_status_priority", status, priority),
        Index("idx_project_creator_status", creator_id, status),
        Index("idx_project_public_featured", is_public, is_featured),
        Index("idx_project_dates", start_date, target_completion_date),
        Index("idx_project_participants", current_participants, max_participants),
    )

    def __repr__(self) -> str:
        return f"<CommunityProject(id={self.id}, title='{self.title[:30]}...', status='{self.status}')>"

    @property
    def is_active(self) -> bool:
        """Check if project is currently active"""
        return self.status == ProjectStatus.ACTIVE

    @property
    def is_completed(self) -> bool:
        """Check if project is completed"""
        return self.status == ProjectStatus.COMPLETED

    @property
    def needs_participants(self) -> bool:
        """Check if project needs more participants"""
        if not self.required_participants:
            return False
        return self.current_participants < self.required_participants

    @property
    def is_overdue(self) -> bool:
        """Check if project is overdue"""
        if not self.target_completion_date or self.is_completed:
            return False
        return datetime.utcnow() > self.target_completion_date

    @property
    def budget_progress_percentage(self) -> float:
        """Calculate budget fundraising progress"""
        if not self.budget_required or self.budget_required == 0:
            return 100.0
        return min(100.0, (float(self.budget_raised) / float(self.budget_required)) * 100)

    def add_participant(self) -> bool:
        """Add a participant if space available"""
        if self.max_participants and self.current_participants >= self.max_participants:
            return False
        self.current_participants += 1
        return True

    def remove_participant(self) -> bool:
        """Remove a participant"""
        if self.current_participants > 0:
            self.current_participants -= 1
            return True
        return False

    def update_progress(self, percentage: int) -> None:
        """Update project progress percentage"""
        self.progress_percentage = max(0, min(100, percentage))
        
        # Auto-complete if 100%
        if percentage >= 100 and self.status != ProjectStatus.COMPLETED:
            self.status = ProjectStatus.COMPLETED
            self.actual_completion_date = func.now()

    def add_budget(self, amount: float) -> None:
        """Add to raised budget"""
        if amount > 0:
            self.budget_raised += amount


class ProjectParticipation(Base):
    """
    Member participation in community projects.
    Tracks roles, contributions, and engagement.
    """
    __tablename__ = "project_participation"

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("community_projects.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    
    # Participation details
    role = Column(String(100), nullable=True, comment="Member's role in project")
    skills_contributed = Column(JSONB, comment="Skills member is contributing")
    
    # Status
    is_active = Column(Boolean, default=True, comment="Whether member is actively participating")
    joined_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    left_at = Column(DateTime(timezone=True), nullable=True)
    
    # Contribution tracking
    hours_contributed = Column(Integer, default=0, comment="Hours spent on project")
    tasks_completed = Column(Integer, default=0, comment="Number of tasks completed")
    last_activity_at = Column(DateTime(timezone=True), nullable=True)
    
    # Performance metrics
    contribution_score = Column(Integer, default=0, comment="Score based on contributions")
    peer_rating = Column(Numeric(3, 2), nullable=True, comment="Average rating from peers")
    feedback = Column(Text, nullable=True, comment="Feedback on participation")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    project = relationship("CommunityProject", backref="participants")
    member = relationship("Member", backref="project_participations")

    # Constraints
    __table_args__ = (
        Index("idx_participation_project_user", project_id, user_id),
        Index("idx_participation_user_active", user_id, is_active),
        Index("idx_participation_project_active", project_id, is_active),
        Index("idx_participation_contribution_score", contribution_score),
    )

    def __repr__(self) -> str:
        return f"<ProjectParticipation(id={self.id}, project_id={self.project_id}, user_id={self.user_id}, role='{self.role}')>"

    @property
    def is_lead(self) -> bool:
        """Check if participant is a project lead"""
        if not self.role:
            return False
        return "lead" in self.role.lower() or "manager" in self.role.lower()

    def record_activity(self, hours: int = 0, tasks: int = 0) -> None:
        """Record activity on the project"""
        if hours > 0:
            self.hours_contributed += hours
        if tasks > 0:
            self.tasks_completed += tasks
        self.last_activity_at = func.now()
        
        # Update contribution score
        self.contribution_score = (self.hours_contributed * 2) + (self.tasks_completed * 5)

    def leave_project(self, reason: str = None) -> None:
        """Mark participant as having left the project"""
        self.is_active = False
        self.left_at = func.now()
        if reason and self.feedback:
            self.feedback += f"\nLeft project: {reason}"
        elif reason:
            self.feedback = f"Left project: {reason}"