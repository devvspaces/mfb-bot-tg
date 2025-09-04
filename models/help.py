# models/help.py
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

class HelpStatus(str, enum.Enum):
    """Enum for help agreement status"""
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    PAID = "paid"
    CONFIRMED = "confirmed"
    OVERDUE = "overdue"
    CANCELLED = "cancelled"

class HelpAgreement(Base):
    """
    Peer-to-peer help agreements between community members.
    Tracks lending/borrowing relationships with repayment terms.
    """
    __tablename__ = "help_agreements"

    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Participants
    seeker_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True, 
                      comment="Member seeking help")
    helper_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True,
                      comment="Member providing help")
    
    # Agreement terms
    amount = Column(Integer, nullable=False, comment="Help amount in smallest currency unit")
    duration_days = Column(Integer, nullable=False, comment="Repayment period in days")
    extended_days = Column(Integer, default=0, comment="Additional days granted")
    
    # Interest and fees (if applicable)
    interest_rate = Column(Numeric(5, 4), default=0, comment="Interest rate as decimal (0-1)")
    platform_fee = Column(Integer, default=0, comment="Platform fee in smallest currency unit")
    
    # Timing
    confirmed_at = Column(DateTime(timezone=True), nullable=True, comment="When helper confirmed")
    deadline_at = Column(DateTime(timezone=True), nullable=False, comment="Repayment deadline")
    repaid_at = Column(DateTime(timezone=True), nullable=True, comment="When repayment was confirmed")
    
    # Status tracking
    status = Column(SQLEnum(HelpStatus), nullable=False, default=HelpStatus.PENDING, index=True)
    
    # Payment tracking
    payment_sent_at = Column(DateTime(timezone=True), nullable=True)
    payment_confirmed_at = Column(DateTime(timezone=True), nullable=True)
    repayment_confirmed_at = Column(DateTime(timezone=True), nullable=True)
    
    # Description and notes
    description = Column(Text, nullable=True, comment="Help description/purpose")
    helper_notes = Column(Text, nullable=True, comment="Notes from helper")
    seeker_notes = Column(Text, nullable=True, comment="Notes from seeker")
    
    # Communication records
    communication_log = Column(JSONB, comment="Log of communications between parties")
    
    # Repayment details
    repayment_amount = Column(Integer, nullable=True, comment="Actual repayment amount")
    repayment_reference = Column(String(255), nullable=True, comment="Repayment transaction reference")
    
    # Rating and feedback
    helper_rating = Column(Integer, nullable=True, comment="Seeker's rating of helper (1-5)")
    seeker_rating = Column(Integer, nullable=True, comment="Helper's rating of seeker (1-5)")
    
    # Additional metadata
    agreement_metadata = Column(JSONB, comment="Additional agreement metadata")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    seeker = relationship("Member", foreign_keys=[seeker_id], backref="help_sought")
    helper = relationship("Member", foreign_keys=[helper_id], backref="help_provided")

    # Indexes for performance
    __table_args__ = (
        Index("idx_help_agreement_seeker_status", seeker_id, status),
        Index("idx_help_agreement_helper_status", helper_id, status),
        Index("idx_help_agreement_deadline_status", deadline_at, status),
        Index("idx_help_agreement_status_created", status, created_at),
        Index("idx_help_agreement_overdue_check", status, deadline_at, repaid_at),
    )

    def __repr__(self) -> str:
        return f"<HelpAgreement(id={self.id}, seeker={self.seeker_id}, helper={self.helper_id}, amount={self.amount}, status='{self.status}')>"

    @property
    def is_active(self) -> bool:
        """Check if agreement is currently active"""
        return self.status in [HelpStatus.ACCEPTED, HelpStatus.PAID]

    @property
    def is_overdue(self) -> bool:
        """Check if agreement is overdue"""
        if self.repaid_at or self.status == HelpStatus.CONFIRMED:
            return False
        return datetime.utcnow() > self.deadline_at

    @property
    def days_remaining(self) -> int:
        """Get days remaining until deadline"""
        if self.repaid_at or self.status == HelpStatus.CONFIRMED:
            return 0
        
        delta = self.deadline_at - datetime.utcnow()
        return max(0, delta.days)

    @property
    def days_overdue(self) -> int:
        """Get days overdue (negative if not overdue)"""
        if self.repaid_at or self.status == HelpStatus.CONFIRMED:
            return 0
        
        delta = datetime.utcnow() - self.deadline_at
        return delta.days if delta.days > 0 else 0

    @property
    def total_duration_with_extension(self) -> int:
        """Get total duration including extensions"""
        return self.duration_days + self.extended_days

    @property
    def expected_repayment_amount(self) -> int:
        """Calculate expected repayment amount with interest"""
        if self.interest_rate and self.interest_rate > 0:
            interest = int(self.amount * float(self.interest_rate))
            return self.amount + interest + self.platform_fee
        return self.amount + self.platform_fee

    def extend_deadline(self, additional_days: int) -> None:
        """Extend the repayment deadline"""
        if additional_days > 0:
            self.extended_days += additional_days
            # Recalculate deadline
            original_deadline = self.deadline_at
            new_deadline = original_deadline + datetime.timedelta(days=additional_days)
            self.deadline_at = new_deadline

    def mark_as_paid(self) -> None:
        """Mark agreement as paid by helper"""
        self.status = HelpStatus.PAID
        self.payment_sent_at = func.now()

    def confirm_repayment(self, amount: int = None, reference: str = None) -> None:
        """Confirm repayment received"""
        self.status = HelpStatus.CONFIRMED
        self.repaid_at = func.now()
        self.repayment_confirmed_at = func.now()
        
        if amount:
            self.repayment_amount = amount
        if reference:
            self.repayment_reference = reference

    def add_communication(self, sender_id: int, message: str, timestamp: datetime = None) -> None:
        """Add communication to the log"""
        if not timestamp:
            timestamp = datetime.utcnow()
        
        if not self.communication_log:
            self.communication_log = []
        
        communication_entry = {
            "sender_id": sender_id,
            "message": message,
            "timestamp": timestamp.isoformat()
        }
        
        # Append to existing log or create new one
        if isinstance(self.communication_log, list):
            self.communication_log.append(communication_entry)
        else:
            self.communication_log = [communication_entry]