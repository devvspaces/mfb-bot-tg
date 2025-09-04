# models/submission.py
from datetime import datetime
from typing import Optional
import enum

from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Text, 
    ForeignKey, Enum as SQLEnum, Index
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from core.database import Base

class SubmissionStatus(str, enum.Enum):
    """Enum for submission status"""
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    CANCELLED = "cancelled"

class UpgradeSubmission(Base):
    """
    ETC fee upgrade submissions from members.
    Tracks requests to increase membership fee tier.
    """
    __tablename__ = "upgrade_submissions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    
    # Fee changes
    prev_fee = Column(Integer, nullable=False, comment="Previous ETC fee")
    new_fee = Column(Integer, nullable=False, comment="Requested new ETC fee")
    fee_difference = Column(Integer, nullable=False, comment="Difference to be paid")
    
    # Status and approval
    status = Column(SQLEnum(SubmissionStatus), default=SubmissionStatus.PENDING, nullable=False, index=True)
    approved_by = Column(Integer, ForeignKey("members.user_id"), nullable=True, comment="Admin who approved")
    approved_at = Column(DateTime(timezone=True), nullable=True)
    
    # Submission details
    reason = Column(Text, nullable=True, comment="Reason for upgrade request")
    admin_notes = Column(Text, nullable=True, comment="Admin notes on submission")
    
    # Payment tracking
    payment_reference = Column(String(255), nullable=True, comment="Payment reference for upgrade fee")
    payment_verified = Column(Boolean, default=False, comment="Whether upgrade payment was verified")
    payment_verified_at = Column(DateTime(timezone=True), nullable=True)
    
    # Metadata
    submission_data = Column(JSONB, comment="Additional submission metadata")
    
    # Timestamps
    submitted_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    member = relationship("Member", foreign_keys=[user_id], backref="upgrade_submissions")
    approver = relationship("Member", foreign_keys=[approved_by])

    # Indexes
    __table_args__ = (
        Index("idx_upgrade_submission_user_status", user_id, status),
        Index("idx_upgrade_submission_status_date", status, submitted_at),
        Index("idx_upgrade_submission_payment_verified", payment_verified, payment_verified_at),
    )

    def __repr__(self) -> str:
        return f"<UpgradeSubmission(id={self.id}, user_id={self.user_id}, prev_fee={self.prev_fee}, new_fee={self.new_fee}, status='{self.status}')>"

    @property
    def is_pending(self) -> bool:
        """Check if submission is still pending"""
        return self.status == SubmissionStatus.PENDING

    @property
    def is_approved(self) -> bool:
        """Check if submission is approved"""
        return self.status == SubmissionStatus.APPROVED

    def approve(self, approved_by_id: int, notes: str = None) -> None:
        """Approve the upgrade submission"""
        self.status = SubmissionStatus.APPROVED
        self.approved_by = approved_by_id
        self.approved_at = func.now()
        if notes:
            self.admin_notes = notes

    def deny(self, denied_by_id: int, notes: str = None) -> None:
        """Deny the upgrade submission"""
        self.status = SubmissionStatus.DENIED
        self.approved_by = denied_by_id
        self.approved_at = func.now()
        if notes:
            self.admin_notes = notes

    def verify_payment(self, reference: str = None) -> None:
        """Mark payment as verified"""
        self.payment_verified = True
        self.payment_verified_at = func.now()
        if reference:
            self.payment_reference = reference


class RenewalSubmission(Base):
    """
    Membership renewal submissions.
    Tracks requests to renew expired or expiring memberships.
    """
    __tablename__ = "renewal_submissions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    
    # Fee details
    prev_fee = Column(Integer, nullable=False, comment="Previous ETC fee")
    new_fee = Column(Integer, nullable=False, comment="Renewal fee (may be different)")
    renewal_period_days = Column(Integer, default=365, comment="Renewal period in days")
    
    # Status and approval
    status = Column(SQLEnum(SubmissionStatus), default=SubmissionStatus.PENDING, nullable=False, index=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    approved_by = Column(Integer, ForeignKey("members.user_id"), nullable=True, comment="Admin who approved")
    
    # Renewal details
    current_expiry_date = Column(DateTime(timezone=True), nullable=True, comment="Current membership expiry")
    new_expiry_date = Column(DateTime(timezone=True), nullable=True, comment="New expiry after renewal")
    
    # Early renewal handling
    is_early_renewal = Column(Boolean, default=False, comment="Whether this is an early renewal")
    days_before_expiry = Column(Integer, nullable=True, comment="Days remaining when renewal was requested")
    
    # Payment tracking
    payment_reference = Column(String(255), nullable=True, comment="Payment reference for renewal")
    payment_verified = Column(Boolean, default=False, comment="Whether renewal payment was verified")
    payment_verified_at = Column(DateTime(timezone=True), nullable=True)
    
    # Admin notes
    admin_notes = Column(Text, nullable=True, comment="Admin notes on renewal")
    member_notes = Column(Text, nullable=True, comment="Member notes/reason for renewal")
    
    # Metadata
    renewal_data = Column(JSONB, comment="Additional renewal metadata")
    
    # Timestamps
    submitted_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    member = relationship("Member", foreign_keys=[user_id], backref="renewal_submissions")
    approver = relationship("Member", foreign_keys=[approved_by])

    # Indexes
    __table_args__ = (
        Index("idx_renewal_submission_user_status", user_id, status),
        Index("idx_renewal_submission_status_date", status, submitted_at),
        Index("idx_renewal_submission_expiry_early", current_expiry_date, is_early_renewal),
        Index("idx_renewal_submission_payment_verified", payment_verified, payment_verified_at),
    )

    def __repr__(self) -> str:
        return f"<RenewalSubmission(id={self.id}, user_id={self.user_id}, fee={self.new_fee}, status='{self.status}')>"

    @property
    def is_pending(self) -> bool:
        """Check if submission is still pending"""
        return self.status == SubmissionStatus.PENDING

    @property
    def is_approved(self) -> bool:
        """Check if submission is approved"""
        return self.status == SubmissionStatus.APPROVED

    def calculate_new_expiry(self, base_date: datetime = None) -> datetime:
        """Calculate new expiry date"""
        if not base_date:
            base_date = self.current_expiry_date or datetime.utcnow()
        
        # If current membership is still valid, extend from expiry date
        # Otherwise extend from current date
        if self.current_expiry_date and self.current_expiry_date > datetime.utcnow():
            base_date = self.current_expiry_date
        else:
            base_date = datetime.utcnow()
        
        return base_date + datetime.timedelta(days=self.renewal_period_days)

    def approve(self, approved_by_id: int, notes: str = None) -> None:
        """Approve the renewal submission"""
        self.status = SubmissionStatus.APPROVED
        self.approved_by = approved_by_id
        self.approved_at = func.now()
        self.new_expiry_date = self.calculate_new_expiry()
        if notes:
            self.admin_notes = notes

    def deny(self, denied_by_id: int, notes: str = None) -> None:
        """Deny the renewal submission"""
        self.status = SubmissionStatus.DENIED
        self.approved_by = denied_by_id
        self.approved_at = func.now()
        if notes:
            self.admin_notes = notes

    def verify_payment(self, reference: str = None) -> None:
        """Mark payment as verified"""
        self.payment_verified = True
        self.payment_verified_at = func.now()
        if reference:
            self.payment_reference = reference