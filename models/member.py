# models/member.py
from datetime import datetime
from typing import Optional, List
import uuid

from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Text, 
    ForeignKey, Numeric, Enum as SQLEnum, Index
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import enum

from core.database import Base

class MemberStatus(str, enum.Enum):
    """Enum for member status"""
    PENDING = "pending"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    EXPIRED = "expired"

class ReferralTier(str, enum.Enum):
    """Enum for referral tiers"""
    CERTIFIED = "certified"
    CIRCLE_BUILDER = "circle_builder"
    BRIDGE_BUILDER = "bridge_builder" 
    CLAN_CREATOR = "clan_creator"
    TRIBE_MASTER = "tribe_master"
    BACKBONE_LEGEND = "backbone_legend"

class Member(Base):
    """
    Main member/user table for the MFB Telegram Bot.
    Contains all user account information, referral data, and status.
    """
    __tablename__ = "members"

    # Primary identification
    user_id = Column(Integer, primary_key=True, comment="Telegram user ID")
    username = Column(String(255), nullable=True, index=True, comment="Telegram username")
    
    # Account status and fees
    status = Column(SQLEnum(MemberStatus), default=MemberStatus.PENDING, nullable=False)
    etc_fee = Column(Integer, nullable=True, comment="ETC fee in smallest currency unit (cents/kobo)")
    mfb_amount = Column(Integer, default=0, comment="MFB amount in smallest currency unit")
    referrer_amount = Column(Integer, default=0, comment="Referrer bonus amount")
    
    # Payment information
    last_payment_ref = Column(String(255), nullable=True, comment="Last payment reference")
    payment_method = Column(String(100), nullable=True, comment="Payment method used")
    
    # Temporal data
    join_date = Column(DateTime(timezone=True), default=func.now(), comment="Member join timestamp")
    expiry_date = Column(DateTime(timezone=True), nullable=True, comment="Membership expiry")
    last_active = Column(DateTime(timezone=True), default=func.now(), comment="Last activity timestamp")
    
    # Invite system
    invite_link = Column(Text, nullable=True, comment="Personal invite link")
    link_expiry_date = Column(DateTime(timezone=True), nullable=True, comment="Invite link expiry")
    
    # Location and preferences
    timezone = Column(String(100), nullable=True, comment="User timezone")
    country = Column(String(100), nullable=True, index=True, comment="User country")
    
    # Referral system
    referrer_id = Column(Integer, ForeignKey("members.user_id"), nullable=True, index=True)
    referrer_username = Column(String(255), nullable=True, comment="Referrer username for easy lookup")
    
    # Certification and tier
    is_certified = Column(Boolean, default=False, nullable=False, index=True)
    referral_tier = Column(SQLEnum(ReferralTier), nullable=True, index=True)
    
    # Referral counts
    total_referrals = Column(Integer, default=0, comment="Total referrals count")
    real_referrals = Column(Integer, default=0, comment="Real (paid) referrals")
    simulated_referrals = Column(Integer, default=0, comment="Simulated referrals")
    
    # Tier-specific referral counts
    referrals_circle_builder = Column(Integer, default=0)
    referrals_bridge_builder = Column(Integer, default=0)
    referrals_clan_creator = Column(Integer, default=0)
    referrals_tribe_master = Column(Integer, default=0)
    referrals_backbone_legend = Column(Integer, default=0)
    
    # Referral system settings
    requested_referrer_change = Column(Boolean, default=False)
    referral_percent = Column(Numeric(5, 4), default=0, comment="Referral percentage (0-1)")
    
    # Account management
    is_paused = Column(Boolean, default=False, comment="Account temporarily paused")
    pending_request = Column(Integer, default=0, comment="Pending request status")
    
    # Terms and privacy
    accepted_tos = Column(Boolean, default=False, nullable=False)
    accepted_privacy = Column(Boolean, default=False, nullable=False) 
    acceptance_date = Column(DateTime(timezone=True), nullable=True)
    
    # Admin roles
    is_bot_admin = Column(Boolean, default=False, nullable=False, index=True)
    is_group_admin = Column(Boolean, default=False, nullable=False)
    
    # Tracking
    last_simulated_upgrade_at = Column(DateTime(timezone=True), nullable=True)
    
    # Metadata (for future expansion)
    metadata_json = Column(JSONB, comment="Flexible JSON storage for additional data")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    referrer = relationship("Member", remote_side=[user_id], backref="referrals")
    profile = relationship("Profile", back_populates="member", uselist=False)
    payment_confirmations = relationship("PaymentConfirmation", back_populates="member")
    payment_transactions = relationship("PaymentTransaction", back_populates="member")
    
    # Indexes for performance
    __table_args__ = (
        Index("idx_member_status_certified", status, is_certified),
        Index("idx_member_referrer_tier", referrer_id, referral_tier),
        Index("idx_member_country_active", country, last_active),
        Index("idx_member_username_lower", func.lower(username)),
    )

    def __repr__(self) -> str:
        return f"<Member(user_id={self.user_id}, username='{self.username}', status='{self.status}')>"

    @property
    def is_active(self) -> bool:
        """Check if member is currently active"""
        return (
            self.status == MemberStatus.ACTIVE and 
            self.is_certified and
            (not self.expiry_date or self.expiry_date > datetime.utcnow())
        )

    @property
    def display_name(self) -> str:
        """Get display name for the member"""
        return self.username or f"User{self.user_id}"

    @property
    def tier_display_name(self) -> str:
        """Get formatted tier name for display"""
        if not self.referral_tier:
            return "No Tier"
        
        tier_names = {
            ReferralTier.CERTIFIED: "Certified 🎓",
            ReferralTier.CIRCLE_BUILDER: "Circle Builder 🟠",
            ReferralTier.BRIDGE_BUILDER: "Bridge Builder 🟡",
            ReferralTier.CLAN_CREATOR: "Clan Creator 🟢",
            ReferralTier.TRIBE_MASTER: "Tribe Master 🔵",
            ReferralTier.BACKBONE_LEGEND: "Backbone Legend 🟣"
        }
        return tier_names.get(self.referral_tier, self.referral_tier.value.replace("_", " ").title())


class Profile(Base):
    """
    Extended profile information for members.
    Separated from main Member table for performance and privacy.
    """
    __tablename__ = "profile"

    user_id = Column(Integer, ForeignKey("members.user_id"), primary_key=True)
    
    # Personal information
    first_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    dob = Column(String(20), nullable=True, comment="Date of birth as string (YYYY-MM-DD)")
    gender = Column(String(20), nullable=True)
    email = Column(String(255), nullable=True, index=True)
    
    # Contact and location
    address = Column(Text, nullable=True)
    phone = Column(String(50), nullable=True)
    country = Column(String(100), nullable=True)
    
    # Profile completion status
    profile_completed = Column(Boolean, default=False, nullable=False)
    
    # Additional profile data (flexible schema)
    profile_data = Column(JSONB, comment="Additional profile information")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationship
    member = relationship("Member", back_populates="profile")

    def __repr__(self) -> str:
        return f"<Profile(user_id={self.user_id}, name='{self.first_name} {self.last_name}')>"

    @property
    def full_name(self) -> str:
        """Get full name"""
        parts = [self.first_name, self.last_name]
        return " ".join(part for part in parts if part)

    @property
    def completion_percentage(self) -> int:
        """Calculate profile completion percentage"""
        fields = [
            self.first_name, self.last_name, self.dob, self.gender,
            self.email, self.address, self.phone, self.country
        ]
        completed = sum(1 for field in fields if field)
        return int((completed / len(fields)) * 100)