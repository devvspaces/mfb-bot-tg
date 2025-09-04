# models/referral.py
from datetime import datetime
from typing import Optional
import enum

from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Text, 
    ForeignKey, Enum as SQLEnum, Index, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from core.database import Base

class ConnectionStatus(str, enum.Enum):
    """Enum for mutual connection status"""
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    BLOCKED = "blocked"

class Invitation(Base):
    """
    Referral invitations sent by members.
    Tracks invite links and invitation outcomes.
    """
    __tablename__ = "invites"

    id = Column(Integer, primary_key=True, autoincrement=True)
    referrer_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    invitee_username = Column(String(255), nullable=False, comment="Username of invited person")
    
    # Invitation details
    invite_code = Column(String(50), nullable=True, unique=True, comment="Unique invitation code")
    invitation_message = Column(Text, nullable=True, comment="Custom invitation message")
    
    # Status tracking
    invited_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    joined_at = Column(DateTime(timezone=True), nullable=True, comment="When invitee actually joined")
    is_successful = Column(Boolean, default=False, comment="Whether invitee completed registration")
    
    # Metadata
    invitation_method = Column(String(50), nullable=True, comment="How invitation was sent (link, direct, etc)")
    invitee_user_id = Column(Integer, ForeignKey("members.user_id"), nullable=True, comment="User ID if they joined")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)

    # Relationships
    referrer = relationship("Member", foreign_keys=[referrer_id], backref="sent_invitations")
    invitee = relationship("Member", foreign_keys=[invitee_user_id], backref="received_invitations")

    # Constraints
    __table_args__ = (
        UniqueConstraint('referrer_id', 'invitee_username', name='uq_referrer_invitee'),
        Index("idx_invitation_referrer_success", referrer_id, is_successful),
        Index("idx_invitation_code_active", invite_code, is_successful),
        Index("idx_invitation_created_success", created_at, is_successful),
    )

    def __repr__(self) -> str:
        return f"<Invitation(id={self.id}, referrer_id={self.referrer_id}, invitee='{self.invitee_username}', successful={self.is_successful})>"

    def mark_as_successful(self, invitee_user_id: int) -> None:
        """Mark invitation as successful when invitee joins"""
        self.is_successful = True
        self.joined_at = func.now()
        self.invitee_user_id = invitee_user_id


class MutualConnection(Base):
    """
    Mutual connections between community members.
    Allows members to connect with each other based on referral tiers.
    """
    __tablename__ = "mutual_connections"

    id = Column(Integer, primary_key=True, autoincrement=True)
    requester_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    target_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    
    # Connection status
    status = Column(SQLEnum(ConnectionStatus), default=ConnectionStatus.PENDING, nullable=False, index=True)
    
    # Request details
    request_message = Column(Text, nullable=True, comment="Message sent with connection request")
    response_message = Column(Text, nullable=True, comment="Response message")
    
    # Timing
    requested_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    responded_at = Column(DateTime(timezone=True), nullable=True)
    
    # Connection metadata
    connection_strength = Column(Integer, default=1, comment="Strength of connection (1-5)")
    interaction_count = Column(Integer, default=0, comment="Number of interactions")
    last_interaction_at = Column(DateTime(timezone=True), nullable=True)
    
    # Connection tags and notes
    tags = Column(JSONB, comment="Tags for categorizing connection")
    notes = Column(Text, nullable=True, comment="Private notes about connection")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    requester = relationship("Member", foreign_keys=[requester_id], backref="connection_requests_sent")
    target = relationship("Member", foreign_keys=[target_id], backref="connection_requests_received")

    # Constraints
    __table_args__ = (
        UniqueConstraint('requester_id', 'target_id', name='uq_mutual_connection'),
        Index("idx_mutual_connection_status_date", status, requested_at),
        Index("idx_mutual_connection_requester_status", requester_id, status),
        Index("idx_mutual_connection_target_status", target_id, status),
    )

    def __repr__(self) -> str:
        return f"<MutualConnection(id={self.id}, requester={self.requester_id}, target={self.target_id}, status='{self.status}')>"

    @property
    def is_pending(self) -> bool:
        """Check if connection is still pending"""
        return self.status == ConnectionStatus.PENDING

    @property
    def is_active(self) -> bool:
        """Check if connection is active (accepted)"""
        return self.status == ConnectionStatus.ACCEPTED

    def accept_connection(self, response_message: str = None) -> None:
        """Accept the connection request"""
        self.status = ConnectionStatus.ACCEPTED
        self.responded_at = func.now()
        if response_message:
            self.response_message = response_message

    def decline_connection(self, response_message: str = None) -> None:
        """Decline the connection request"""
        self.status = ConnectionStatus.DECLINED
        self.responded_at = func.now()
        if response_message:
            self.response_message = response_message

    def block_connection(self) -> None:
        """Block the connection (prevents future requests)"""
        self.status = ConnectionStatus.BLOCKED
        self.responded_at = func.now()

    def record_interaction(self) -> None:
        """Record an interaction between connected members"""
        if self.is_active:
            self.interaction_count += 1
            self.last_interaction_at = func.now()

    def update_strength(self, new_strength: int) -> None:
        """Update connection strength (1-5)"""
        if 1 <= new_strength <= 5:
            self.connection_strength = new_strength