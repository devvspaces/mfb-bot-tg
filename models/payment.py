# models/payment.py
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

class PaymentStatus(str, enum.Enum):
    """Enum for payment status"""
    PENDING = "pending"
    CONFIRMED = "confirmed"
    DENIED = "denied"
    FAILED = "failed"
    REFUNDED = "refunded"

class PaymentPurpose(str, enum.Enum):
    """Enum for payment purposes"""
    SUBSCRIPTION = "subscription"
    UPGRADE = "upgrade"
    RENEWAL = "renewal"
    DONATION = "donation"
    ACCOUNT_TRANSFER = "account_transfer"
    PROJECT_FUNDING = "project_funding"

class PaymentConfirmation(Base):
    """
    Payment confirmation requests submitted by users.
    Used for manual payment verification workflow.
    """
    __tablename__ = "payment_confirmations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    
    # Payment amounts (in smallest currency unit - cents/kobo)
    etc_fee = Column(Integer, nullable=False, comment="ETC fee amount")
    mfb_amount = Column(Integer, default=0, comment="MFB amount")
    referrer_amount = Column(Integer, default=0, comment="Referrer bonus amount")
    
    # Payment metadata
    payment_date = Column(DateTime(timezone=True), default=func.now())
    referrer_username = Column(String(255), nullable=True, comment="Referrer for this payment")
    proof_reference = Column(Text, nullable=True, comment="Payment proof reference/description")
    
    # Status and approval
    status = Column(SQLEnum(PaymentStatus), nullable=False, default=PaymentStatus.PENDING)
    confirmed_by = Column(String(255), nullable=True, comment="Admin who confirmed payment")
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationship
    member = relationship("Member", back_populates="payment_confirmations")

    # Indexes
    __table_args__ = (
        Index("idx_payment_confirmation_status_date", status, created_at),
        Index("idx_payment_confirmation_user_status", user_id, status),
    )

    def __repr__(self) -> str:
        return f"<PaymentConfirmation(id={self.id}, user_id={self.user_id}, amount={self.etc_fee}, status='{self.status}')>"

    @property
    def total_amount(self) -> int:
        """Get total payment amount"""
        return self.etc_fee + self.mfb_amount + self.referrer_amount

    @property
    def is_pending(self) -> bool:
        """Check if payment is still pending"""
        return self.status == PaymentStatus.PENDING

    @property
    def is_approved(self) -> bool:
        """Check if payment is approved/confirmed"""
        return self.status == PaymentStatus.CONFIRMED


class PaymentTransaction(Base):
    """
    Automated payment transactions processed through payment gateway.
    Contains transaction details and verification status.
    """
    __tablename__ = "payment_transactions"

    tx_ref = Column(String(255), primary_key=True, comment="Unique transaction reference")
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    
    # Transaction details
    amount = Column(Numeric(10, 2), nullable=False, comment="Transaction amount in major currency unit")
    purpose = Column(SQLEnum(PaymentPurpose), nullable=False, index=True)
    status = Column(SQLEnum(PaymentStatus), nullable=False, index=True)
    
    # Payment gateway information
    gateway = Column(String(50), nullable=True, comment="Payment gateway used (flutterwave, paystack, etc)")
    gateway_reference = Column(String(255), nullable=True, comment="Gateway transaction reference")
    gateway_fee = Column(Numeric(10, 2), nullable=True, comment="Gateway processing fee")
    
    # Verification
    verified_at = Column(DateTime(timezone=True), nullable=True)
    verification_method = Column(String(100), nullable=True, comment="How payment was verified")
    
    # Raw response from payment gateway
    raw_response = Column(JSONB, comment="Raw response from payment gateway")
    
    # Additional metadata
    transaction_metadata = Column(JSONB, comment="Additional transaction metadata")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationship
    member = relationship("Member", back_populates="payment_transactions")

    # Indexes
    __table_args__ = (
        Index("idx_payment_transaction_purpose_status", purpose, status),
        Index("idx_payment_transaction_user_date", user_id, created_at),
        Index("idx_payment_transaction_gateway_ref", gateway, gateway_reference),
    )

    def __repr__(self) -> str:
        return f"<PaymentTransaction(tx_ref='{self.tx_ref}', user_id={self.user_id}, amount={self.amount}, status='{self.status}')>"

    @property
    def net_amount(self) -> Optional[Numeric]:
        """Get net amount after gateway fees"""
        if self.gateway_fee is not None:
            return self.amount - self.gateway_fee
        return self.amount

    @property
    def is_verified(self) -> bool:
        """Check if transaction is verified"""
        return self.verified_at is not None and self.status == PaymentStatus.CONFIRMED

    @property
    def is_successful(self) -> bool:
        """Check if transaction completed successfully"""
        return self.status == PaymentStatus.CONFIRMED

    def set_gateway_response(self, response_data: dict, gateway_name: str = None):
        """Set gateway response data"""
        self.raw_response = response_data
        if gateway_name:
            self.gateway = gateway_name
        
        # Extract common fields from response
        if isinstance(response_data, dict):
            if "reference" in response_data:
                self.gateway_reference = str(response_data["reference"])
            if "gateway_response" in response_data:
                self.gateway_reference = str(response_data["gateway_response"])
            if "fee" in response_data:
                self.gateway_fee = float(response_data["fee"])

    def mark_as_verified(self, verification_method: str = "automated"):
        """Mark transaction as verified"""
        self.verified_at = func.now()
        self.verification_method = verification_method
        self.status = PaymentStatus.CONFIRMED