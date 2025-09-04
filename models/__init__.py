# models/__init__.py
"""
SQLAlchemy models for the MFB Telegram Bot.

This package contains all database models using SQLAlchemy ORM 
with async PostgreSQL support.
"""

from core.database import Base

# Import all models to ensure they're registered with Base.metadata
from .member import Member, Profile, ReferralTier
from .payment import PaymentConfirmation, PaymentTransaction, PaymentStatus, PaymentPurpose
from .help import HelpAgreement, HelpStatus
from .match import MatchRequest, RequestPenalty, RequestType, RequestCategory
from .test import TestResult, TestAttempt
from .referral import Invitation, MutualConnection, ConnectionStatus
from .submission import UpgradeSubmission, RenewalSubmission, SubmissionStatus
from .financial import FinancialData
from .project import CommunityProject, ProjectParticipation, ProjectStatus, ProjectPriority
from .partner import Partner, PartnerReferral, PartnerType, PartnershipStatus
from .analytics import BotAnalytics, UsageStats, SystemLog, EventType
from .transfer import PendingAccountTransfer, TransferStatus

# Export all models
__all__ = [
    "Base",
    # Core entities
    "Member", "Profile", "ReferralTier",
    # Payment system
    "PaymentConfirmation", "PaymentTransaction", "PaymentStatus", "PaymentPurpose",
    # Help system
    "HelpAgreement", "HelpStatus",
    # Matching system
    "MatchRequest", "RequestPenalty", "RequestType", "RequestCategory",
    # Testing system
    "TestResult", "TestAttempt",
    # Referral system
    "Invitation", "MutualConnection", "ConnectionStatus",
    # Submission workflows
    "UpgradeSubmission", "RenewalSubmission", "SubmissionStatus",
    # Financial data
    "FinancialData",
    # Project system
    "CommunityProject", "ProjectParticipation", "ProjectStatus", "ProjectPriority",
    # Partner system
    "Partner", "PartnerReferral", "PartnerType", "PartnershipStatus",
    # Analytics and system
    "BotAnalytics", "UsageStats", "SystemLog", "EventType",
    # Transfer system
    "PendingAccountTransfer", "TransferStatus",
]