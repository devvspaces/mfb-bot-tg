# models/transfer.py
from datetime import datetime, timedelta
from typing import Optional
import enum

from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, 
    ForeignKey, Numeric, Enum as SQLEnum, Index
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from core.database import Base

class TransferStatus(str, enum.Enum):
    """Enum for account transfer status"""
    PENDING = "pending"
    APPROVED = "approved" 
    DECLINED = "declined"

class PendingAccountTransfer(Base):
    """
    Account transfer requests between old and new member accounts.
    Manages the process of transferring account ownership.
    """
    __tablename__ = "pending_account_transfers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Account IDs involved in transfer
    old_user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True,
                        comment="Original account user ID")
    new_user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True,
                        comment="New account user ID requesting transfer")
    
    # Transfer details
    fee_paid = Column(Numeric(12, 2), nullable=False, comment="Transfer fee amount paid")
    status = Column(SQLEnum(TransferStatus), default=TransferStatus.PENDING, nullable=False, index=True)
    
    # Timing
    requested_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, 
                       comment="Auto-approval deadline (14 days from request)")
    approved_at = Column(DateTime(timezone=True), nullable=True, 
                        comment="When transfer was approved")
    
    # Approval tracking
    auto_approved = Column(Boolean, default=False, comment="Whether transfer was auto-approved")
    approved_by = Column(String(255), nullable=True, comment="Admin/referrer who approved")
    decline_reason = Column(String(500), nullable=True, comment="Reason for decline")
    
    # Additional metadata
    transfer_notes = Column(String(1000), nullable=True, comment="Additional notes about transfer")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    old_member = relationship("Member", foreign_keys=[old_user_id], backref="outgoing_transfers")
    new_member = relationship("Member", foreign_keys=[new_user_id], backref="incoming_transfers")

    # Indexes for performance
    __table_args__ = (
        Index("idx_transfer_status_expires", status, expires_at),
        Index("idx_transfer_old_new_status", old_user_id, new_user_id, status),
        Index("idx_transfer_requested_status", requested_at, status),
        Index("idx_transfer_auto_approved", auto_approved, approved_at),
    )

    def __repr__(self) -> str:
        return f"<PendingAccountTransfer(id={self.id}, old_id={self.old_user_id}, new_id={self.new_user_id}, status='{self.status}')>"

    @property
    def is_pending(self) -> bool:
        """Check if transfer is still pending"""
        return self.status == TransferStatus.PENDING

    @property 
    def is_approved(self) -> bool:
        """Check if transfer is approved"""
        return self.status == TransferStatus.APPROVED

    @property
    def is_expired(self) -> bool:
        """Check if transfer request has expired"""
        if self.is_approved:
            return False
        return datetime.utcnow() >= self.expires_at

    @property
    def days_until_expiry(self) -> int:
        """Get days remaining until auto-approval"""
        if self.is_approved:
            return 0
        delta = self.expires_at - datetime.utcnow()
        return max(0, delta.days)

    def approve(self, approved_by: str = None, auto_approved: bool = False) -> None:
        """Approve the transfer request"""
        self.status = TransferStatus.APPROVED
        self.approved_at = func.now()
        self.auto_approved = auto_approved
        if approved_by:
            self.approved_by = approved_by

    def decline(self, reason: str = None, declined_by: str = None) -> None:
        """Decline the transfer request"""
        self.status = TransferStatus.DECLINED
        if reason:
            self.decline_reason = reason
        if declined_by:
            self.approved_by = declined_by  # Reusing field for who took action

    @classmethod
    def create_transfer_request(cls, old_user_id: int, new_user_id: int, fee_paid: float) -> 'PendingAccountTransfer':
        """Create a new transfer request with 14-day expiry"""
        expires_at = datetime.utcnow() + timedelta(days=14)
        
        return cls(
            old_user_id=old_user_id,
            new_user_id=new_user_id,
            fee_paid=fee_paid,
            expires_at=expires_at
        )