# models/match.py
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

class RequestType(str, enum.Enum):
    """Enum for match request types"""
    BUY = "buy"
    SELL = "sell"

class RequestCategory(str, enum.Enum):
    """Enum for request categories"""
    ELECTRONICS = "electronics"
    CLOTHING = "clothing"
    BOOKS = "books"
    FURNITURE = "furniture"
    VEHICLES = "vehicles"
    SERVICES = "services"
    FOOD = "food"
    HEALTH = "health"
    EDUCATION = "education"
    OTHER = "other"

class MatchRequest(Base):
    """
    Buy/sell matching requests for community marketplace.
    Members can post what they want to buy or sell.
    """
    __tablename__ = "match_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("members.user_id"), nullable=False, index=True)
    username = Column(String(255), nullable=False, comment="Username for easy contact")
    
    # Request details
    type = Column(SQLEnum(RequestType), nullable=False, index=True)
    category = Column(SQLEnum(RequestCategory), nullable=False, index=True)
    
    # Pricing (in smallest currency unit)
    budget = Column(Integer, nullable=True, comment="Budget for buying (max amount)")
    price = Column(Integer, nullable=True, comment="Selling price")
    
    # Description and location
    description = Column(Text, nullable=False, comment="Item/service description")
    location = Column(String(255), nullable=True, comment="Location for meetup/delivery")
    
    # Request metadata
    tags = Column(JSONB, comment="Search tags for better matching")
    images = Column(JSONB, comment="Image URLs or references")
    specifications = Column(JSONB, comment="Detailed specifications")
    
    # Status and visibility
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    is_fulfilled = Column(Boolean, default=False, nullable=False)
    fulfilled_at = Column(DateTime(timezone=True), nullable=True)
    
    # Expiration
    expires_at = Column(DateTime(timezone=True), nullable=True, comment="Request expiration")
    
    # Matching statistics
    view_count = Column(Integer, default=0, comment="Number of views")
    match_count = Column(Integer, default=0, comment="Number of matches found")
    contact_count = Column(Integer, default=0, comment="Number of contacts made")
    
    # Timestamps
    created_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationship
    member = relationship("Member", backref="match_requests")

    # Indexes for performance
    __table_args__ = (
        Index("idx_match_request_type_category", type, category),
        Index("idx_match_request_location_active", location, is_active),
        Index("idx_match_request_user_type", user_id, type),
        Index("idx_match_request_budget_price", budget, price),
        Index("idx_match_request_created_active", created_at, is_active),
        Index("idx_match_request_expires_active", expires_at, is_active),
        # Composite index for buy/sell matching
        Index("idx_match_request_sell_matching", type, category, price, is_active),
        Index("idx_match_request_buy_matching", type, category, budget, is_active),
    )

    def __repr__(self) -> str:
        return f"<MatchRequest(id={self.id}, user_id={self.user_id}, type='{self.type}', category='{self.category}')>"

    @property
    def is_expired(self) -> bool:
        """Check if request has expired"""
        if not self.expires_at:
            return False
        return datetime.utcnow() > self.expires_at

    @property
    def is_buy_request(self) -> bool:
        """Check if this is a buy request"""
        return self.type == RequestType.BUY

    @property
    def is_sell_request(self) -> bool:
        """Check if this is a sell request"""
        return self.type == RequestType.SELL

    @property
    def display_price(self) -> Optional[int]:
        """Get the relevant price for display"""
        return self.price if self.is_sell_request else self.budget

    def increment_view_count(self) -> None:
        """Increment view count"""
        self.view_count += 1

    def increment_match_count(self) -> None:
        """Increment match count"""
        self.match_count += 1

    def increment_contact_count(self) -> None:
        """Increment contact count"""
        self.contact_count += 1

    def mark_as_fulfilled(self) -> None:
        """Mark request as fulfilled"""
        self.is_fulfilled = True
        self.fulfilled_at = func.now()
        self.is_active = False

    def deactivate(self) -> None:
        """Deactivate the request"""
        self.is_active = False


class RequestPenalty(Base):
    """
    Penalties applied to users for request violations.
    Implements cooldown periods for abuse prevention.
    """
    __tablename__ = "request_penalties"

    user_id = Column(Integer, ForeignKey("members.user_id"), primary_key=True)
    
    # Penalty details
    cooldown_until = Column(DateTime(timezone=True), nullable=False, comment="Cooldown expiration")
    penalty_reason = Column(String(255), nullable=True, comment="Reason for penalty")
    violation_count = Column(Integer, default=1, comment="Number of violations")
    
    # Penalty metadata
    penalty_type = Column(String(50), nullable=True, comment="Type of penalty")
    applied_by = Column(Integer, ForeignKey("members.user_id"), nullable=True, comment="Admin who applied penalty")
    
    # Timestamps
    applied_at = Column(DateTime(timezone=True), default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    # Relationships
    member = relationship("Member", foreign_keys=[user_id], backref="request_penalties")
    applied_by_admin = relationship("Member", foreign_keys=[applied_by])

    def __repr__(self) -> str:
        return f"<RequestPenalty(user_id={self.user_id}, cooldown_until='{self.cooldown_until}', violations={self.violation_count})>"

    @property
    def is_active(self) -> bool:
        """Check if penalty is still active"""
        return datetime.utcnow() < self.cooldown_until

    @property
    def remaining_hours(self) -> int:
        """Get remaining cooldown hours"""
        if not self.is_active:
            return 0
        
        delta = self.cooldown_until - datetime.utcnow()
        return max(0, int(delta.total_seconds() / 3600))

    def extend_penalty(self, additional_hours: int) -> None:
        """Extend the penalty period"""
        if additional_hours > 0:
            new_end = max(self.cooldown_until, datetime.utcnow()) + datetime.timedelta(hours=additional_hours)
            self.cooldown_until = new_end
            self.violation_count += 1