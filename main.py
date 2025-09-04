# main.py
# Standard library
import asyncio
import nest_asyncio

# Third-party
import aiosqlite

# Intra-project
from bot import IntegratedBot
from core.cache import UserCache
from core.config import (
    DB_NAME,
    GROUP_ID,
    TOKEN,
    logger
)
from module.broadcast import BroadcastSystem
from module.education import FinancialEducation
from module.financial import FinancialHealth
from module.metrics import MetricsTracker
from module.payment import PaymentProcessor
from module.matcher import MatchRequests
from module.donation import DonationFlow
from module.brands import BrandDeals
from module.admin import AdminCommands
from module.recognition import PublicRecognition
from module.referral import ReferralSystem
from module.renewal import RenewalFlow
from module.security import SecurityErrors
from module.subscription import Subscription
from module.upgrade import UpgradeFlow

TESTING_PHASE_ACTIVE = True  # Toggle this manually when needed
reset_done = False  # Global guard to prevent double execution

async def reset_database_file(db_file):
    """Conditionally wipes all user data during testing, preserving schema and skipping wipe after setup."""
    global reset_done
    if not TESTING_PHASE_ACTIVE or reset_done:
        return  # ✅ Skip if already done or testing not active

    try:
        async with aiosqlite.connect(db_file) as db:
            tables_to_clear = [
                "members",
                "settings",
                "payment_confirmations",
                "milestone_achievements",
                "service_profiles",
                "dating_profiles",
                "order_posts",
                "user_interactions",
                "command_metrics",
                "error_logs",
                "gdpr_deletion_requests"
            ]

            for table in tables_to_clear:
                await db.execute(f"DELETE FROM {table}")

            await db.commit()
            print("✅ Test data wiped. Schema preserved.")
            reset_done = True  # ✅ Mark as done
    except Exception as e:
        print(f"❌ Error resetting database: {e}")

async def main():
    user_cache = UserCache()
    bot = IntegratedBot(TOKEN, GROUP_ID, DB_NAME)

    # Features initialized
    try:
        bot.metrics = MetricsTracker(DB_NAME)  # Needs to be first since other modules depend on it
        bot.payment = PaymentProcessor(bot)  # Needs bot for sending payment notifications
        bot.security = SecurityErrors(bot, metrics=bot.metrics)  # Needs bot for admin notifications
        bot.broadcast = BroadcastSystem()  # Needs bot for broadcasting
        bot.recognition = PublicRecognition(bot)  # Needs bot for recognition messages
        bot.matcher = MatchRequests(DB_NAME)  # Just needs DB access
        bot.admin = AdminCommands(bot, GROUP_ID)  # Needs bot for admin commands
        bot.donation = DonationFlow(bot, GROUP_ID, referral_system=bot.referral, payment_processor=bot.payment)  # Needs bot for donation flows
        bot.brands = BrandDeals(GROUP_ID, bot.payment)  # Needs bot for brand deals
        bot.education = FinancialEducation(metrics=bot.metrics, referral_system=bot.referral)        
        bot.subscription = Subscription(bot, group_id=bot.group_id, referral_system=bot.referral, metrics=bot.metrics, payment_processor=bot.payment, recognition=bot.recognition)  # Needs bot for payment flows
        bot.referral = ReferralSystem(bot)  # Needs bot for referral notifications
        bot.upgrade = UpgradeFlow(bot, GROUP_ID, referral_system=bot.referral, payment_processor=bot.payment)  # Needs bot for upgrade flows
        bot.renewal = RenewalFlow(bot, GROUP_ID, referral_system=bot.referral, payment_processor=bot.payment)  # Needs bot for renewal flows
        bot.financial = FinancialHealth(bot, DB_NAME)
    except Exception as e:
        logger.critical(f"Failed to initialize features: {e}")
        raise

    await bot.create_tables()  # ✅ Ensure tables are created first
    if TESTING_PHASE_ACTIVE:
        await reset_database_file(DB_NAME)

    await bot.run()
    logger.info("🚀 Bot is now polling...")
    await bot.application.initialize()
    await bot.application.start()
    await bot.application.updater.start_polling()

    try:
        await asyncio.Event().wait()
    except (KeyboardInterrupt, SystemExit):
        logger.info("🛑 Shutdown signal received.")
    finally:
        logger.info("Starting graceful shutdown...")
        tasks = [
            bot.application.updater.stop(),
            bot.application.stop(),
            bot.application.shutdown(),
            user_cache.close()
        ]
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("Shutdown complete")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except RuntimeError as e:
        if "already running" in str(e):
            nest_asyncio.apply()
            asyncio.get_event_loop().run_until_complete(main())
        else:
            raise
