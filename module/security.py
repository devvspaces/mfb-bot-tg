# module/security.py
# Standard library
import re
import io
import sqlite3
import traceback
from datetime import datetime, timedelta

# Third-party
import aiosqlite
from telegram import User, Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, CommandHandler, CallbackQueryHandler, filters, Application, MessageHandler
from telegram.constants import ParseMode, ChatAction

# Intra-project
from core.config import ADMIN_IDS, SUPPORT_GROUP_ID, logger
from core.db_utils import get_async_db_connection
from core.tg_utils import is_bot_admin
from module.metrics import MetricsTracker

class SecurityErrors:
    def __init__(self, metrics: MetricsTracker):  # Add bot parameter
        self.metrics = metrics

    async def system_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await is_bot_admin(update.effective_user.id):
            await update.message.reply_text("❌ Admin access required.")
            return

        try:
            stats = await self.metrics.get_system_stats_async()
            text = (
                f"📊 *System Statistics:*\n\n"
                f"• Total Members: {stats.get('total_members', 0)}\n"
                f"• Active Members: {stats.get('active_members', 0)}\n"
                f"• Lessons Completed: {stats.get('lessons_completed_total', 0)}\n"
                f"• Milestone Achievers: {stats.get('total_milestones_achieved', 0)}"
            )
            await update.message.reply_text(text, parse_mode="Markdown")

        except Exception as e:
            logger.error(f"Error fetching system stats: {e}")
            await update.message.reply_text("❌ Couldn't retrieve system statistics.")

    async def delete_user(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await is_bot_admin(update.effective_user.id):
            await update.message.reply_text("❌ Admin access required.")
            return

        if len(context.args) != 1:
            await update.message.reply_text("❗ Usage: /delete_user @username")
            return

        username = context.args[0].lstrip("@")

        try:
            async with get_async_db_connection() as db:
                await db.execute("DELETE FROM members WHERE username = ?", (username,))
                await db.commit()

            await update.message.reply_text(f"✅ @{username} has been deleted from the system.")

        except Exception as e:
            logger.error(f"Error deleting user @{username}: {e}")
            await update.message.reply_text("❌ Couldn't delete the user.")

    def _handle_db_error(self, error: Exception, context: str) -> str:
        """Generates user-friendly error messages based on error type"""
        if isinstance(error, sqlite3.OperationalError):
            return f"🔧 Database maintenance in progress. Please try again later. ({context})"
        elif isinstance(error, sqlite3.IntegrityError):
            return f"⚠️ Data conflict detected. Please contact support. ({context})"
        else:
            return f"❌ Unexpected error during {context}. Our team has been notified."

    async def delete_flagged_content(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Comply with Telegram's content rules - deletes media."""
        try:
            if update.message and update.message.effective_attachment:
                await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)
                await update.message.delete()
                logger.info(f"Deleted media from user {update.effective_user.id}")
        except Exception as e:
            logger.error(f"Error deleting flagged content: {e}")
    
    
    async def notify_referrer(self, referrer: tuple, user: User, deletion_time: str, context: ContextTypes.DEFAULT_TYPE):
        if referrer:
            try:
                await context.bot.send_message(
                    chat_id=referrer[0],
                    text=(
                        f"📢 *Referral Deletion Notice*\n\n"
                        f"@{user.username} scheduled deletion on {deletion_time[:10]}.\n"
                        f"User ID: `{user.id}`\n\n"
                        "This may affect your referral structure."
                    ),
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception as e:
                logger.error(f"Failed to notify referrer {referrer[1]}: {e}")
    
    
    async def notify_group_admins(self, user: User, deletion_time: str, context: ContextTypes.DEFAULT_TYPE):
        try:
            await context.bot.send_message(
                context.bot_data.get("group_id_raw"),
                f"⚙️ *GDPR Request Logged*\n\n"
                f"User: @{user.username or user.id}\n"
                f"Scheduled for: {deletion_time[:10]}",
                parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:
            logger.error(f"Failed to notify group admins: {e}")
    
    
    async def handle_gdpr_request(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        deletion_time = (datetime.utcnow() + timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    
        try:
            async with get_async_db_connection() as db:
                await db.execute("""
                    INSERT OR REPLACE INTO gdpr_deletion_requests
                    (user_id, username, request_time, scheduled_deletion_time, referrer_id)
                    VALUES (?, ?, datetime('now'), ?, 
                    (SELECT referrer_id FROM members WHERE user_id = ?))
                """, (user.id, user.username, deletion_time, user.id))
                await db.commit()
    
                async with db.execute("""
                    SELECT user_id, username FROM members 
                    WHERE user_id = (SELECT referrer_id FROM members WHERE user_id = ?)
                """, (user.id,)) as cursor:
                    referrer = await cursor.fetchone()
    
            await update.message.reply_text(
                f"⚠️ *Deletion Scheduled for {deletion_time[:10]}*\n\n"
                "The following data will be erased:\n"
                "• Account profile\n• Transaction history\n• Referral network\n"
                "• Financial records\n• All messages\n\n"
                "Cancel anytime with /cancel_deletion",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🚫 Cancel Deletion", callback_data="cancel_deletion")]
                ])
            )
    
            await self.notify_referrer(referrer, user, deletion_time, context)
            await self.notify_group_admins(user, deletion_time, context)
    
        except Exception as e:
            logger.error(f"Error handling GDPR request for {user.id}: {e}")
            await update.message.reply_text("❌ Could not process deletion request. Please try again later.")
    
    
    async def cancel_deletion(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            async with get_async_db_connection() as db:
                await db.execute("DELETE FROM gdpr_deletion_requests WHERE user_id=?", (update.effective_user.id,))
                await db.commit()
    
            await update.message.reply_text(
                "🛑 *Deletion Cancelled*\n\nYour data remains intact.",
                parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:
            logger.error(f"Failed to cancel deletion for {update.effective_user.id}: {e}")
            await update.message.reply_text("❌ Could not cancel deletion request. Please try again later.")
    
    
    async def process_scheduled_deletions(self, context: ContextTypes.DEFAULT_TYPE):
        try:
            async with get_async_db_connection() as db:
                async with db.execute("""
                    SELECT user_id, username, referrer_id
                    FROM gdpr_deletion_requests
                    WHERE datetime('now') >= scheduled_deletion_time
                """) as cursor:
                    deletions = await cursor.fetchall()
    
                for user_id, username, referrer_id in deletions:
                    try:
                        await db.execute("BEGIN")
                        for table in ["members", "milestone_achievements", "user_interactions"]:
                            await db.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
                        await db.execute("DELETE FROM gdpr_deletion_requests WHERE user_id=?", (user_id,))
                        await db.commit()
    
                        await context.bot.send_message(
                            user_id,
                            "*✅ Account Deletion Complete*\n\nAll your data has been erased.",
                            parse_mode=ParseMode.MARKDOWN
                        )
                        if referrer_id:
                            await context.bot.send_message(
                                referrer_id,
                                f"ℹ️ *Deletion Completed*\n\n"
                                f"@{username}'s account was deleted on `{datetime.utcnow():%Y-%m-%d}`.",
                                parse_mode=ParseMode.MARKDOWN
                            )
                    except Exception as deletion_error:
                        await db.rollback()
                        logger.critical(f"Failed to process deletion for user_id {user_id}: {deletion_error}")
        except Exception as e:
            logger.critical(f"Scheduled GDPR deletion process failed: {e}")
    
    
    async def detect_brute_force(self, user_id: int) -> bool:
        try:
            async with get_async_db_connection() as db:
                await db.execute("""
                    INSERT INTO security_logs (user_id, event_type, timestamp)
                    VALUES (?, 'failed_attempt', datetime('now'))
                """, (user_id,))
                await db.commit()
    
                async with db.execute("""
                    SELECT COUNT(*) FROM security_logs
                    WHERE user_id = ? AND timestamp >= datetime('now','-5 minutes')
                """, (user_id,)) as cursor:
                    result = await cursor.fetchone()
                    attempts = result[0] if result else 0
    
                if attempts > 5:
                    await db.execute("UPDATE members SET is_paused = 1 WHERE user_id = ?", (user_id,))
                    await db.commit()
                    return True
    
        except Exception as e:
            logger.error(f"Brute-force detection error for user_id {user_id}: {e}")
        return False
    
    
    async def is_maintenance(self) -> bool:
        query = "SELECT value FROM settings WHERE key='maintenance'"
        async with get_async_db_connection() as db:
            async with db.execute(query) as cursor:
                result = await cursor.fetchone()
                return bool(result and result[0] == 'true')
    
    
    async def set_maintenance(self, enabled: bool):
        query = "INSERT OR REPLACE INTO settings (key, value) VALUES ('maintenance', ?)"
        async with get_async_db_connection() as db:
            await db.execute(query, ('true' if enabled else 'false',))
            await db.commit()
    
    
    async def error_handler(self, update: object, context: ContextTypes.DEFAULT_TYPE):
        error = context.error
        logger.critical("⚠️ Unhandled exception occurred", exc_info=True)
    
        chat_id = getattr(update, "effective_chat", None)
        if chat_id and getattr(chat_id, "id", None):
            try:
                await context.bot.send_message(
                    chat_id=chat_id.id,
                    text="⚠️ *An unexpected error occurred.* Our team has been notified.",
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception as notify_user_error:
                logger.error(f"Failed to notify user about error: {notify_user_error}")
    
        error_trace = "".join(traceback.format_exception(type(error), error, error.__traceback__))
        error_trace_short = error_trace[-1000:] if len(error_trace) > 1000 else error_trace
    
        admin_alert = (
            f"🚨 *Bot Error Alert*\n\n"
            f"*Type:* `{type(error).__name__}`\n"
            f"*Message:* `{str(error)}`\n"
            f"*Update:* `{repr(update)[:500]}`\n\n"
            f"*Traceback:*\n```\n{error_trace_short}\n```"
        )
    
        for admin_id in ADMIN_IDS:
            try:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=admin_alert,
                    parse_mode=ParseMode.MARKDOWN
                )
            except Exception as admin_notify_error:
                logger.critical(f"Failed to notify admin {admin_id}: {admin_notify_error}")

    def register_security_handlers(self, app: Application) -> None:
        """Register all security-related handlers with the application."""
        security = SecurityErrors(metrics=self.metrics)
        
        # Command handlers
        app.add_handler(CommandHandler("system_stats", security.system_stats))
        app.add_handler(CommandHandler("delete_user", security.delete_user))
        app.add_handler(CommandHandler("report", security.report))
        app.add_handler(CommandHandler("gdpr_request", security.handle_gdpr_request))
        app.add_handler(CommandHandler("cancel_deletion", security.cancel_deletion))
        
        # Message handlers
        app.add_handler(MessageHandler(filters.ATTACHMENT, security.delete_flagged_content))
        
        # Callback handlers
        app.add_handler(CallbackQueryHandler(security.cancel_deletion, pattern="^cancel_deletion$"))
        
        # Error handler
        app.add_error_handler(security.error_handler)