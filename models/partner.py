# models/partner.py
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

class PartnerType(str, enum.Enum):
    """Enum for partner types"""
    BUSINESS = "business"
    EDUCATIONAL = "educational"
    NON_PROFIT = "non_profit"
    GOVERNMENT = "government"
    INDIVIDUAL = "individual"
    STARTUP = "startup"

class PartnershipStatus(str, enum.Enum):
    """Enum for partnership status"""
    ACTIVE = "active"
    PENDING = "pending"
    SUSPENDED = "suspended"
    TERMINATED = "terminated"
    EXPIRED = "expired"

class Partner(Base):
    """
    External partners providing services to community members.
    Tracks partner organizations and their offerings.
    """
    __tablename__ = "partners"

    id = Column(Integer, primary_key=True, autoincrement=True)
    
    # Basic information
    name = Column(String(255), nullable=False, comment="Partner organization name")
    legal_name = Column(String(255), nullable=True, comment="Legal business name")
    description = Column(Text, nullable=False, comment="Partner description and services")
    
    # Partner classification
    partner_type = Column(SQLEnum(PartnerType), nullable=False, index=True)
    industry = Column(String(100), nullable=True, comment="Industry or sector")
    specialization = Column(String(200), nullable=True, comment="Area of specialization")
    
    # Contact information
    website = Column(String(500), nullable=True, comment="Partner website URL")
    email = Column(String(255), nullable=True, comment="Primary contact email")
    phone = Column(String(50), nullable=True, comment="Contact phone number")
    
    # Address
    address = Column(Text, nullable=True, comment="Physical address")
    city = Column(String(100), nullable=True)
    country = Column(String(100), nullable=True)
    postal_code = Column(String(20), nullable=True)
    
    # Partnership details
    partnership_start_date = Column(DateTime(timezone=True), nullable=True)
    partnership_end_date = Column(DateTime(timezone=True), nullable=True)
    status = Column(SQLEnum(PartnershipStatus), default=PartnershipStatus.PENDING, nullable=False, index=True)
    
    # Services offered
    services_offered = Column(JSONB, comment="List of services offered to community")
    service_categories = Column(JSONB, comment="Categories of services")
    pricing_structure = Column(JSONB, comment="Pricing information for services")
    
    # Member benefits
    member_discounts = Column(JSONB, comment="Discounts available to community members")
    exclusive_offers = Column(JSONB, comment="Special offers for members")
    referral_bonus = Column(Numeric(10, 2), nullable=True, comment="Referral bonus amount")
    
    # Performance metrics
    total_referrals = Column(Integer, default=0, comment="Total referrals sent")
    successful_conversions = Column(Integer, default=0, comment="Successful conversions")
    revenue_generated = Column(Numeric(15, 2), default=0, comment="Revenue generated through partnership")
    
    # Social media and marketing
    social_media_links = Column(JSONB, comment="Social media profiles")
    logo_url = Column(String(500), nullable=True, comment="Partner logo URL")
    marketing_materials = Column(JSONB, comment="Marketing materials and resources")
    
    # Quality and verification
    is_verified = Column(Boolean, default=False, comment="Whether partner is verified")
    verification_date = Column(DateTime(timezone=True), nullable=True)
    verified_by = Column(Integer, ForeignKey("members.user_id"), nullable=True)
    
    # Ratings and feedback
    average_rating = Column(Numeric(3, 2), nullable=True, comment="Average member rating")
    total_reviews = Column(Integer, default=0, comment="Total number of reviews")
    featured = Column(Boolean, default=False, comment="Whether partner is featured")
    
    # Additional information
    tags = Column(JSONB, comment="Tags for categorization and search")
    additional_info = Column(JSONB, comment="Additional partner information")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    verifier = relationship("Member", foreign_keys=[verified_by])

    # Indexes
    __table_args__ = (
        Index("idx_partner_type_status", partner_type, status),
        Index("idx_partner_country_type", country, partner_type),
        Index("idx_partner_verified_featured", is_verified, featured),
        Index("idx_partner_rating_reviews", average_rating, total_reviews),
        Index("idx_partner_partnership_dates", partnership_start_date, partnership_end_date),
    )

    def __repr__(self) -> str:
        return f"<Partner(id={self.id}, name='{self.name}', type='{self.partner_type}', status='{self.status}')>"

    @property
    def is_active(self) -> bool:
        """Check if partnership is currently active"""
        return self.status == PartnershipStatus.ACTIVE

    @property
    def is_expired(self) -> bool:
        """Check if partnership has expired"""
        if not self.partnership_end_date:
            return False
        return datetime.utcnow() > self.partnership_end_date

    @property
    def conversion_rate(self) -> float:
        """Calculate conversion rate from referrals"""
        if self.total_referrals == 0:
            return 0.0
        return (self.successful_conversions / self.total_referrals) * 100

    @property
    def revenue_per_referral(self) -> float:
        """Calculate average revenue per referral"""
        if self.total_referrals == 0:
            return 0.0
        return float(self.revenue_generated) / self.total_referrals

    def update_rating(self, new_rating: float) -> None:
        """Update average rating with new review"""
        if not self.average_rating:
            self.average_rating = new_rating
            self.total_reviews = 1
        else:
            # Calculate new average
            total_points = float(self.average_rating) * self.total_reviews
            total_points += new_rating
            self.total_reviews += 1
            self.average_rating = total_points / self.total_reviews

    def record_referral(self, converted: bool = False, revenue: float = 0) -> None:
        """Record a new referral"""
        self.total_referrals += 1
        if converted:
            self.successful_conversions += 1
        if revenue > 0:
            self.revenue_generated += revenue

    def verify_partner(self, verifier_id: int) -> None:
        """Verify the partner"""
        self.is_verified = True
        self.verification_date = func.now()
        self.verified_by = verifier_id


class PartnerReferral(Base):
    """
    Referrals made to partners by community members.
    Tracks referral outcomes and rewards.
    """
    __tablename__ = "partner_referrals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    partner_id = Column(Integer, ForeignKey("partners.id"), nullable=False, index=True)
    referrer_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    
    # Referred member information
    referred_name = Column(String(255), nullable=True, comment="Name of referred person")
    referred_contact = Column(String(255), nullable=True, comment="Contact info of referred person")
    referred_member_id = Column(Integer, ForeignKey("members.user_id"), nullable=True)
    
    # Referral details
    service_requested = Column(String(255), nullable=True, comment="Service requested")
    referral_code = Column(String(50), nullable=True, unique=True, comment="Unique referral code")
    
    # Status tracking
    referral_date = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    contacted_date = Column(DateTime(timezone=True), nullable=True)
    converted_date = Column(DateTime(timezone=True), nullable=True)
    
    # Outcome
    is_converted = Column(Boolean, default=False, comment="Whether referral converted")
    conversion_value = Column(Numeric(12, 2), nullable=True, comment="Value of converted sale")
    
    # Rewards
    referral_bonus_paid = Column(Numeric(10, 2), nullable=True, comment="Bonus paid to referrer")
    bonus_paid_date = Column(DateTime(timezone=True), nullable=True)
    
    # Feedback
    partner_feedback = Column(Text, nullable=True, comment="Feedback from partner")
    referrer_notes = Column(Text, nullable=True, comment="Notes from referrer")
    
    # Metadata
    referral_channel = Column(String(50), nullable=True, comment="How referral was made")
    additional_data = Column(JSONB, comment="Additional referral data")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    partner = relationship("Partner", backref="referrals")
    referrer = relationship("Member", foreign_keys=[referrer_id], backref="partner_referrals_made")
    referred_member = relationship("Member", foreign_keys=[referred_member_id], backref="partner_referrals_received")

    # Indexes
    __table_args__ = (
        Index("idx_referral_partner_date", partner_id, referral_date),
        Index("idx_referral_referrer_converted", referrer_id, is_converted),
        Index("idx_referral_code_converted", referral_code, is_converted),
        Index("idx_referral_conversion_value", conversion_value, converted_date),
    )

    def __repr__(self) -> str:
        return f"<PartnerReferral(id={self.id}, partner_id={self.partner_id}, referrer_id={self.referrer_id}, converted={self.is_converted})>"

    @property
    def is_pending(self) -> bool:
        """Check if referral is still pending"""
        return not self.is_converted and not self.contacted_date

    @property
    def days_since_referral(self) -> int:
        """Get days since referral was made"""
        return (datetime.utcnow() - self.referral_date).days

    def mark_contacted(self) -> None:
        """Mark referral as contacted by partner"""
        self.contacted_date = func.now()

    def mark_converted(self, value: float = None, bonus: float = None) -> None:
        """Mark referral as converted"""
        self.is_converted = True
        self.converted_date = func.now()
        if value:
            self.conversion_value = value
        if bonus:
            self.referral_bonus_paid = bonus
            self.bonus_paid_date = func.now()

    def pay_bonus(self, amount: float) -> None:
        """Record bonus payment"""
        self.referral_bonus_paid = amount
        self.bonus_paid_date = func.now()