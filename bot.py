# bot.py
# Standard library
import re
import time
from datetime import datetime, time as datetime_time

# Third-party
import aiosqlite
import asyncio
from telegram import (
    BotCommand,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    Update,
)
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    Defaults,
    MessageHandler,
    filters,
)
from telegram.constants import ParseMode

# Intra-project
from core.config import (
    SUPPORT_GROUP_ID,
    logger,
)
from core.constants import (
    BOT_ADMIN_MENU,
    GROUP_ADMIN_MENU,
    MEMBER_MENU,
)
from core.db_utils import (
    db_fetchone,
    db_fetchall,
    get_async_db_connection,
)
from core.tg_utils import (
    is_group_admin,
    is_bot_admin,
    is_registered_member,
    is_certified_member
)
from core.helpers import refresh_username

from module.broadcast import BroadcastSystem
from module.education import FinancialEducation
from module.financial import FinancialHealth
from module.metrics import MetricsTracker
from module.matcher import MatchRequests
from module.recognition import PublicRecognition
from module.donation import DonationFlow
from module.brands import BrandDeals
from module.admin import AdminCommands
from module.referral import ReferralSystem
from module.renewal import RenewalFlow
from module.subscription import Subscription
from module.upgrade import UpgradeFlow
from module.security import SecurityErrors
from module.payment import PaymentProcessor

class IntegratedBot:
    """Main bot class that integrates all feature module."""
    
    # Constants specific to this module
    CACHE_TTL = 300  # 5 minutes
    CACHE_MAX_SIZE = 1000
    GDPR_DELETION_TIME = datetime_time(hour=0, minute=1)  # 00:01 UTC
    
    def __init__(self, token: str, group_id: int, db_name: str):
        """Initialize the bot with core components."""
        self.token = token
        self.group_id = group_id
        self.db_name = db_name
        
        # Initialize core Telegram application
        self.application = ApplicationBuilder().token(self.token).build()
        
        # Initialize subsystems
        self._init_subsystems()
        self.payment = PaymentProcessor()
        self.security = SecurityErrors(self.metrics)
        
        # Setup caching
        self._user_cache: dict[int, dict] = {}
        self._cache_lock = asyncio.Lock()
        
        # Register handlers and jobs
        self.register_handlers()
        self.schedule_jobs()
        
    def _create_application(self) -> Application:
        """Configure and create the Telegram Application."""
        defaults = Defaults(
            parse_mode=ParseMode.MARKDOWN,
        )
        return ApplicationBuilder() \
            .token(self.token) \
            .defaults(defaults) \
            .post_init(self.on_post_init) \
            .build()
    
    def _init_subsystems(self):
        """Initialize all feature module."""
        self.payment = PaymentProcessor()
        self.referral = ReferralSystem(self)
        self.metrics = MetricsTracker(self.db_name)
        self.security = SecurityErrors(self.metrics)
        self.subscription = Subscription(
            referral_system=self.referral,
            payment_processor=self.payment,
            metrics=self.metrics,
            recognition=self.recognition,
            group_id=self.group_id
        )
        self.matcher = MatchRequests(self.db_name)
        self.upgrade = UpgradeFlow(
            group_id=self.group_id,
            referral_system=self.referral,
            payment_processor=self.payment
        )
        self.renewal = RenewalFlow(
            group_id=self.group_id,
            referral_system=self.referral,
            payment_processor=self.payment
        )
        self.brands = BrandDeals(
            group_id=self.group_id,
            payment_processor=self.payment
        )
        self.admin = AdminCommands(self, admin_chat_id=SUPPORT_GROUP_ID)
        self.donation = DonationFlow(
            group_id=self.group_id,
            referral_system=self.referral,
            payment_processor=self.payment
        )
        self.recognition = PublicRecognition(self.application.bot)
        self.education = FinancialEducation(self.metrics, self.referral)
        self.broadcast = BroadcastSystem()
        self.financial = FinancialHealth(self.db_name)

        # Initialize state trackers
        self.user_progress = {}  # {user_id: {"completed_lessons": [(topic,lesson)]}}
    
    def register_handlers(self):
        """Register all command and callback handlers."""
        # Core command handlers
        self.application.add_handler(CommandHandler("start", self.menu))
        self.application.add_handler(CommandHandler("about", self.about))

        # Admin command handlers
        self.application.add_handler(CommandHandler("setup_group", self.setup_group))
        
        # General message handlers
        self.application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_text))

        # Register all feature module handlers
        if hasattr(self.subscription, "register_handlers"):
            self.subscription.register_subscription_handlers(self.application)

        if hasattr(self.referral, "register_handlers"):
            self.referral.register_referral_handlers(self.application)

        if hasattr(self.broadcast, "register_handlers"):
            self.broadcast.register_broadcast_handlers(self.application)

        if hasattr(self.recognition, "register_handlers"):
            self.recognition.register_recognition_handlers(self.application)

        if hasattr(self.education, "register_handlers"):
            self.education.register_education_handlers(self.application, metrics_tracker=self.metrics, referral_system=self.referral)

        if hasattr(self.admin, "register_handlers"):
            self.admin.register_admin_handlers(self.application)

        if hasattr(self.matcher, "register_handlers"):
            self.matcher.register_matcher_handlers(self.application)

        if hasattr(self.metrics, "register_handlers"):
            self.metrics.register_metrics_handlers(self.application)

        if hasattr(self.security, "register_handlers"):
            self.security.register_security_handlers(self.application)
        
        if hasattr(self.upgrade, "register_handlers"):
            self.upgrade.register_upgrade_handlers(self.application)

        if hasattr(self.renewal, "register_handlers"):
            self.renewal.register_renewal_handlers(self.application)

        if hasattr(self.donation, "register_handlers"):
            self.donation.register_donation_handlers(self.application)

        if hasattr(self.financial, "register_handlers"):
            self.financial.register_financial_handlers(self.application)

        # Catch-all fallback for callback queries
        self.application.add_handler(CallbackQueryHandler(self.button_handler))

        logger.info("All handlers registered")

    def schedule_jobs(self):
        """Schedule recurring background jobs."""
        try:
            self.application.job_queue.run_daily(
                callback=self._process_scheduled_deletions,
                time=self.GDPR_DELETION_TIME,
                name="gdpr_deletion_processor"
            )
    
            # Add weekly pulse reminder every Sunday at 9am
            self.application.job_queue.run_daily(
                callback=self.weekly_pulse_reminder,
                time=datetime_time(hour=9, minute=0),
                days=(6,),  # Sunday
                name="weekly_pulse"
            )
    
            logger.info("Scheduled jobs initialized")
    
        except Exception as e:
            logger.error(f"Failed to schedule jobs: {e}")

    async def _process_scheduled_deletions(self, context: ContextTypes.DEFAULT_TYPE):
        """Process GDPR deletion requests scheduled for today."""
        try:
            async with get_async_db_connection() as db:
                async with db.execute(
                    "SELECT user_id FROM gdpr_deletion_requests WHERE scheduled_deletion_time <= datetime('now')"
                ) as cursor:
                    rows = await cursor.fetchall()
                for row in rows:
                    user_id = row["user_id"]
                    await db.execute("DELETE FROM members WHERE user_id = ?", (user_id,))
                    await db.execute("DELETE FROM gdpr_deletion_requests WHERE user_id = ?", (user_id,))
                await db.commit()
            logger.info(f"Processed GDPR deletions for {len(rows)} users.")
        except Exception as e:
            logger.error(f"Error processing GDPR deletions: {e}")
    
    async def create_tables(self):
        """Initialize all required database tables asynchronously with proper syntax."""
        async with get_async_db_connection() as db:
            await db.execute("""
                CREATE TABLE IF NOT EXISTS members (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT,
                    status TEXT DEFAULT 'pending', 
                    etc_fee INTEGER,  -- Stored in smallest currency unit (e.g., kobo)
                    mfb_amount INTEGER DEFAULT 0,
                    referrer_amount INTEGER DEFAULT 0,
                    last_payment_ref TEXT,
                    payment_method TEXT,
                    join_date TEXT,
                    expiry_date TEXT,
                    invite_link TEXT,
                    link_expiry_date TEXT,
                    timezone TEXT,
                    country TEXT,
                    referrer_id INTEGER,
                    referrer_username TEXT,
                    is_certified BOOLEAN DEFAULT 0,
                    referral_tier TEXT,
                    total_referrals INTEGER DEFAULT 0,
                    real_referrals INTEGER DEFAULT 0,
                    simulated_referrals INTEGER DEFAULT 0,
                    referrals_circle_builder INTEGER DEFAULT 0,
                    referrals_bridge_builder INTEGER DEFAULT 0,
                    referrals_clan_creator INTEGER DEFAULT 0,
                    referrals_tribe_master INTEGER DEFAULT 0,
                    referrals_backbone_legend INTEGER DEFAULT 0,
                    requested_referrer_change BOOLEAN DEFAULT 0,
                    referral_percent INTEGER DEFAULT 0,
                    is_paused BOOLEAN DEFAULT 0,
                    pending_request INTEGER DEFAULT 0,
                    accepted_tos BOOLEAN DEFAULT FALSE,
                    accepted_privacy BOOLEAN DEFAULT FALSE,
                    acceptance_date TEXT,
                    is_bot_admin INTEGER DEFAULT 0,
                    is_group_admin INTEGER DEFAULT 0,
                    last_simulated_upgrade_at TEXT,
                    last_active TEXT
                )
            """)
    
            await db.execute("""
                CREATE TABLE profile (
                    user_id INTEGER PRIMARY KEY,
                    first_name TEXT,
                    last_name TEXT,
                    dob TEXT,
                    gender TEXT,
                    email TEXT,
                    address TEXT,
                    phone TEXT,
                    country TEXT,
                    profile_completed BOOLEAN DEFAULT FALSE
                )
            """)
            
            await db.execute("""
                CREATE TABLE invites (
                    referrer_id INTEGER,
                    invitee_username TEXT,
                    created_at INTEGER DEFAULT (strftime('%s','now')),
                    UNIQUE(referrer_id, invitee_username)
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS mutual_connections (
                    requester_id INTEGER,
                    target_id INTEGER,
                    status TEXT DEFAULT 'pending', -- 'pending', 'accepted', 'declined'
                    requested_at TEXT,
                    responded_at TEXT,
                    PRIMARY KEY (requester_id, target_id)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS payment_confirmations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    etc_fee INTEGER NOT NULL,
                    mfb_amount INTEGER DEFAULT 0,
                    referrer_amount INTEGER DEFAULT 0,
                    payment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    referrer_username TEXT,
                    status TEXT NOT NULL CHECK(status IN ('pending', 'confirmed', 'denied')),
                    created_at TEXT DEFAULT (datetime('now')),
                    confirmed_by TEXT,
                    confirmed_at TEXT,
                    proof_reference TEXT,
                    FOREIGN KEY(user_id) REFERENCES members(user_id)
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS payment_transactions (
                tx_ref TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                purpose TEXT NOT NULL,
                status TEXT NOT NULL,
                verified_at DATETIME,
                raw_response TEXT,
                FOREIGN KEY (user_id) REFERENCES members(user_id)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS upgrade_submissions (
                    user_id INTEGER PRIMARY KEY,
                    prev_fee INTEGER,
                    new_fee INTEGER,
                    status TEXT DEFAULT 'pending',
                    approved_by TEXT,
                    approved_at TEXT,
                    FOREIGN KEY(user_id) REFERENCES members(user_id)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS renewal_submissions (
                    user_id INTEGER PRIMARY KEY,
                    prev_fee INTEGER NOT NULL,
                    new_fee INTEGER NOT NULL,
                    status TEXT DEFAULT 'pending',
                    approved_at TEXT,
                    approved_by TEXT,
                    FOREIGN KEY(user_id) REFERENCES members(user_id)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS user_interactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id BIGINT NOT NULL,
                    command_used TEXT NOT NULL,
                    timestamp TEXT DEFAULT (datetime('now'))
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS bonus_activity_log (
                    user_id INTEGER NOT NULL,
                    activity TEXT NOT NULL,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(user_id, activity)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS test_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    score INTEGER NOT NULL,
                    certified BOOLEAN NOT NULL DEFAULT 0,
                    test_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    duration_seconds INTEGER
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS verification_assignments (
                    user_id INTEGER NOT NULL,           -- User being verified
                    assigned_user_id INTEGER NOT NULL,  -- Verifier user
                    verified BOOLEAN DEFAULT FALSE,
                    verified_at TIMESTAMP,
                    PRIMARY KEY (user_id, assigned_user_id),
                    FOREIGN KEY (user_id) REFERENCES members(user_id),
                    FOREIGN KEY (assigned_user_id) REFERENCES members(user_id)
                )
            """)
            
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_verification_assignments ON verification_assignments(user_id, assigned_user_id)
            """)
            
            await db.execute("""
                CREATE INDEX IF NOT EXISTS idx_user_finances ON user_finances(user_id)
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS test_attempts (
                    attempt_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    attempt_date TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    passed BOOLEAN NOT NULL,
                    retake_eligible_date TEXT NOT NULL
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS financial_data (
                    user_id INTEGER PRIMARY KEY,
                    monthly_income REAL DEFAULT 0,
                    monthly_expenses REAL DEFAULT 0,
                    assets_value REAL DEFAULT 0,
                    savings REAL DEFAULT 0,
                    liquid_cash REAL DEFAULT 0,
                    no_interest_debt REAL DEFAULT 0,
                    interest_debt_amount REAL DEFAULT 0,
                    interest_rate REAL DEFAULT 0,
                    assets_income REAL DEFAULT 0
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS match_requests (
                    user_id INTEGER,
                    username TEXT,
                    type TEXT CHECK(type IN ('buy', 'sell')),
                    category TEXT,
                    budget INTEGER,
                    price INTEGER,
                    description TEXT,
                    location TEXT,
                    created_at INTEGER,
                    PRIMARY KEY (user_id, type)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS request_penalties (
                    user_id INTEGER PRIMARY KEY,
                    cooldown_until INTEGER
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS help_agreements (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    seeker_id INTEGER NOT NULL,
                    helper_id INTEGER NOT NULL,
                    amount INTEGER NOT NULL,
                    duration_days INTEGER NOT NULL,
                    confirmed_at INTEGER,
                    deadline_at INTEGER,
                    repaid_at INTEGER,
                    extended_days INTEGER DEFAULT 0,
                    status TEXT CHECK(status IN ('pending', 'accepted', 'declined', 'paid', 'confirmed')) DEFAULT 'pending'
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS pulse_check (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    score INTEGER,
                    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS project_funding (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    project_usdt_cost INTEGER NOT NULL,
                    approved_percent INTEGER NOT NULL,
                    approved_usdt_amount INTEGER NOT NULL,
                    remaining_usdt_to_pay INTEGER NOT NULL,
                    is_fully_paid BOOLEAN DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            await db.execute("""
                CREATE TABLE projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    project_name TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    status TEXT DEFAULT 'pending',
                    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS donation_deductions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    reason TEXT NOT NULL,
                    amount_usdt INTEGER NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS community_metrics (
                    metric_date TEXT NOT NULL,
                    country TEXT NOT NULL,
                    total_members INTEGER,
                    active_members INTEGER,
                    circle_builders INTEGER,
                    bridge_builders INTEGER,
                    clan_creators INTEGER,
                    tribe_masters INTEGER,
                    backbone_legends INTEGER,
                    PRIMARY KEY (metric_date, country)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS partner_deals ( 
                    id INTEGER PRIMARY KEY AUTOINCREMENT, 
                    title TEXT NOT NULL, 
                    description TEXT NOT NULL, 
                    link TEXT NOT NULL, 
                    impressions INTEGER DEFAULT 0, 
                    clicks INTEGER DEFAULT 0, 
                    expires_at INTEGER NOT NULL, 
                    posted_by INTEGER NOT NULL, 
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP 
                )
            """)
            
            await db.execute("""
                CREATE TABLE IF NOT EXISTS system_settings (
                    initialized BOOLEAN DEFAULT FALSE
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS donations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    amount REAL NOT NULL,
                    tx_ref TEXT NOT NULL UNIQUE,
                    donated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES members(user_id)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS gdpr_deletion_requests (
                    user_id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL,
                    request_time TEXT NOT NULL,
                    scheduled_deletion_time TEXT NOT NULL,
                    referrer_id INTEGER,
                    FOREIGN KEY(user_id) REFERENCES members(user_id)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS command_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    command_name TEXT NOT NULL,
                    response_time REAL NOT NULL,
                    timestamp TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY(user_id) REFERENCES members(user_id)
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS daily_command_usage (
                    user_id INTEGER,
                    command_name TEXT,
                    usage_date TEXT,
                    count INTEGER DEFAULT 1,
                    PRIMARY KEY (user_id, command_name, usage_date)
                )
            """)

            await db.execute("""
                CREATE TABLE tier_upgrades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    tier TEXT,
                    approved_at TEXT,
                    simulated BOOLEAN DEFAULT 0
                )
            """)

            await db.execute("""
                CREATE TABLE IF NOT EXISTS security_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    timestamp TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY(user_id) REFERENCES members(user_id)
                )
            """)
    
            await db.execute("""
                CREATE TABLE IF NOT EXISTS error_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    error_type TEXT NOT NULL,
                    error_message TEXT NOT NULL,
                    timestamp TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY(user_id) REFERENCES members(user_id)
                )
            """)
    
            await db.commit()
            logger.info("✅ All tables created or verified successfully.")
    
    async def on_post_init(self, app: Application):
        """Post-initialization tasks."""
        await self._set_bot_commands(app)
        logger.info("Bot initialization complete")
    
    async def _set_bot_commands(self, app: Application):
        """Set bot commands for private chats."""
        commands = [
            BotCommand("start", "Show welcome message and stats"),
            BotCommand("about", "Learn about MFB Community"),
            BotCommand("subscribe", "Join the private community"),
            BotCommand("learn_finances", "Financial education"),
            BotCommand("search_service", "Find professional services"),
            BotCommand("search_dating", "Find connections"),
            BotCommand("search_listings", "Find offers and products"),
        ]
        
        try:
            await app.bot.set_my_commands(
                commands=commands,
                scope=BotCommandScopeAllPrivateChats()
            )
            # Clear commands in group
            await app.bot.set_my_commands(
                commands=[],
                scope=BotCommandScopeChat(chat_id=self.group_id)
            )
            logger.info("Bot commands set successfully")
        except Exception as e:
            logger.error(f"Failed to set bot commands: {e}")
    
    async def menu(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        user_id = user.id
        await refresh_username(update.effective_user.id, update.effective_user.username)
    
        # ✅ STEP 1: Handle referral start link
        if context.args and context.args[0].startswith("r="):
            referred_username = context.args[0].split("=", 1)[1]
    
            existing = await db_fetchone(
                "SELECT referrer_username FROM members WHERE user_id = ? AND referrer_username IS NOT NULL",
                (user_id,)
            )
    
            if not existing:
                is_valid = await is_certified_member(username=referred_username)
                if is_valid:
                    context.user_data["referrer_username"] = referred_username
                    logger.info(f"Referral detected via start link: @{referred_username}")
                else:
                    logger.warning(f"Invalid or uncertified referral via start link: @{referred_username}")
    
        # ✅ STEP 2: Fetch live stats
        total_certified = await self.get_total_certified_members()
        new_this_week = await self.get_weekly_new_subscriptions()
        bonuses_paid = await self.get_weekly_bonuses_paid()
    
        stats_text = (
            f"📊 *MFB at a Glance:*\n"
            f"• 👤 Certified Members: {total_certified:,}\n"
            f"• 🆕 New This Week: {new_this_week:,}\n"
            f"• 💸 Weekly Bonuses Paid: {bonuses_paid:,} USDT"
        )
    
        # ✅ STEP 3: Show different message depending on membership
        if await is_registered_member(user_id):
            intro = (
                "👋 *Welcome back to MFB!*\n\n"
                f"{stats_text}\n"
                "• ⚙️ Full Menu: /menu\n\n"
            )
    
            menu_text = intro + MEMBER_MENU
    
            if await is_bot_admin(user_id):
                menu_text += "\n\n" + GROUP_ADMIN_MENU + "\n\n" + BOT_ADMIN_MENU
            elif await is_group_admin(update, context):
                menu_text += "\n\n" + GROUP_ADMIN_MENU
    
            await update.message.reply_text(menu_text, parse_mode=ParseMode.MARKDOWN)
    
        else:
            welcome = (
                "🎉 *Welcome to My Financial Backbone (MFB)!*\n\n"
                "You're now part of a growing community reshaping financial habits through daily income, savings discipline, and support circles.\n\n"
                f"{stats_text}\n\n"
                "🧭 Ready to take charge of your finances?\n"
                "• 📖 Learn the basics with /learn_finances\n"
                "• ℹ️ Discover how MFB works via /about\n"
                "• 🧑‍💼 Join us officially with /subscribe\n"
                "• 🔍 Browse services and offers via /search"
            )
    
            await update.message.reply_text(welcome, parse_mode=ParseMode.MARKDOWN)

    async def get_total_certified_members(self):
        async with get_async_db_connection() as db:
            row = await db_fetchone("SELECT COUNT(*) FROM members WHERE is_certified = 1")
            return row["total"] if row else 0
    
    async def get_weekly_new_subscriptions(self):
        async with get_async_db_connection() as db:
            row = await db_fetchone("SELECT COUNT(*) as total FROM members WHERE join_date >= datetime('now', '-7 days')")
            return row["total"] if row else 0
    
    async def get_weekly_bonuses_paid(self):
        async with get_async_db_connection() as db:
            row = await db_fetchone("SELECT COALESCE(SUM(amount_paid), 0) as total FROM bonuses WHERE paid_at >= datetime('now', '-7 days')")
            return row["total"] if row else 0
    
    async def get_cached_user_data(self, user_id: int):
        """Get user data with async-safe caching"""
        async with self._cache_lock:
            if user_id in self._user_cache:
                return self._user_cache[user_id]

        # Async DB fetch
        query = """
            SELECT * FROM members WHERE user_id = ?
        """
        async with get_async_db_connection() as db:
            async with db.execute(query, (user_id,)) as cursor:
                data = await cursor.fetchone()

        # Cache it
        async with self._cache_lock:
            self._user_cache[user_id] = data
            return data

    async def get_setting(self, key: str):
        """Fetch setting asynchronously with proper error handling"""
        try:
            async with get_async_db_connection() as db:
                async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
                    row = await cursor.fetchone()
                    return row[0] if row else None
        except Exception as e:
            logger.error(f"Database error fetching setting '{key}': {e}")
            return None

    async def set_setting(self, key: str, value: str, db=None):
        """Set setting asynchronously with optional connection reuse"""
        query = """
            INSERT OR REPLACE INTO settings (key, value)
            VALUES (?, ?)
        """
        if db:
            await db.execute(query, (key, value))
        else:
            async with get_async_db_connection() as db:
                await db.execute(query, (key, value))
                await db.commit()

    async def setup_group(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await is_bot_admin(update.effective_user.id):
            await update.message.reply_text("❌ Only group admins can run this command.")
            return

        existing_setup = await self.get_setting("setup_complete")
        if existing_setup == "true":
            await update.message.reply_text("⚠️ Group setup has already been completed.")
            return

        await self.set_setting("setup_complete", "true")

        logger.info(f"Group setup completed by @{update.effective_user.username} ({update.effective_user.id})")

        await update.message.reply_text(
            f"✅ Group setup complete for *{update.effective_chat.title}*.",
            parse_mode=ParseMode.MARKDOWN
        )

    async def button_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Catch-all for unmatched callback queries."""
        query = update.callback_query
        logger.warning(f"Unhandled callback received: {query.data}")
        await query.answer(
            "⚠️ *This action isn't available right now.*",
            show_alert=True,
        )

    async def about(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(
            "*💼 About My Financial Backbone (MFB)*\n\n"
            "MFB is a Financial Literacy Community with amazing features.\n"
            "We reward certified members who've completed our curriculum based on:\n\n"
            "• Their direct referrals (Builder Bonus)\n"
            "• Personal milestones they achieve (Milestone Bonus)\n"
            "• Their support in helping their own referrals grow (Referrer Milestone Bonus)\n\n"
            "We *do not* reward passive network growth.\n"
            "We *do not* operate multi-level payouts.\n"
            "All earnings are tied to *certification*, *performance*, and *saving habits*.\n\n"
            "🔗 Visit our official page: [My Financial Backbone](https://t.me/myfinancialbackbonemfb)",
            parse_mode=ParseMode.MARKDOWN,
            disable_web_page_preview=True
        )
    
    async def handle_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        text = update.message.text.strip()
        username = user.username or "NoUsername"
        chat_id = update.effective_chat.id

        # 💬 1. Handle support group replies (ex-reply_to_user logic)
        if update.message.reply_to_message and chat_id == SUPPORT_GROUP_ID:
            try:
                original = update.message.reply_to_message
                if not original.forward_from:
                    await update.message.reply_text("❗ I can only reply to forwarded user messages.")
                    return

                forwarded_user = original.forward_from
                await context.bot.send_message(
                    chat_id=forwarded_user.id,
                    text=f"💬 *Support Response:*\n\n```\n{text}\n```",
                    parse_mode=ParseMode.MARKDOWN
                )
                await update.message.reply_text("✅ Message delivered to user.")
                logger.info(f"Support replied to @{forwarded_user.username or forwarded_user.id}")
            except Exception as e:
                logger.error(f"❌ Error sending support reply: {e}")
                await update.message.reply_text("❌ Failed to deliver message to user.")
            return

        # 💠 2. Handle subscription flow (awaiting referrer)
        if context.user_data.get("awaiting_referrer"):
            await self.subscription.handle_referrer_input(update, context)
            return

        # ❓ 4. Fallback for unrecognized text
        logger.info(f"Received text from {username}: {text}")
        await update.message.reply_text(
            "🤖 *I received your message but didn’t understand it.*"
            "Please use the menu or a command.",
            parse_mode=ParseMode.MARKDOWN
        )
        
    async def weekly_pulse_reminder(self, context: ContextTypes.DEFAULT_TYPE):
        try:
            users = await db_fetchall("SELECT user_id FROM members WHERE subscription_status = 'paid'")
            if not users:
                return
    
            message = (
                "🧘 *Weekly Pulse Check*\n\n"
                "On a scale of 1 to 5, how confident do you feel financially this week?\n\n"
                "Reply using:\n"
                "`/pulse 1` (Very Worried)\n"
                "`/pulse 2`\n"
                "`/pulse 3`\n"
                "`/pulse 4`\n"
                "`/pulse 5` (Very Confident)"
            )
    
            for row in users:
                try:
                    await context.bot.send_message(
                        chat_id=row["user_id"],
                        text=message,
                        parse_mode=ParseMode.MARKDOWN
                    )
                except Exception as e:
                    logger.warning(f"Pulse reminder failed for {row['user_id']}: {e}")
    
        except Exception as e:
            logger.error(f"[weekly_pulse_reminder] Failed: {e}")
            
    
    async def run(self):
        """Start the bot."""
        try:
            await self.create_tables()
            logger.info("Starting bot polling...")
            await self.application.run_polling(
                allowed_updates=Update.ALL_TYPES,
                close_loop=False
            )
        except Exception as e:
            logger.critical(f"Bot crashed: {e}")
            raise
