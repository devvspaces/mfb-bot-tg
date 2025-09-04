# module/recognition.py
import asyncio

# Third-party
from telegram import User
from telegram.ext import Application

# Intra-project
from core.config import logger
from core.db_utils import db_fetchall, get_async_db_connection, db_fetchone
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, CommandHandler, MessageHandler, filters
from telegram.constants import ParseMode

PROFILE_FIELDS = [
    ("first_name", "📝 What's your *First Name*?"),
    ("last_name", "📝 What's your *Last Name*?"),
    ("dob", "📅 Enter your *Date of Birth* (YYYY-MM-DD):"),
    ("gender", "🚻 What is your *Gender*? (Male/Female/Other)"),
    ("email", "📧 Enter your *Email Address*"),
    ("address", "🏠 What's your *Residential Address*?"),
    ("phone", "📱 Enter your *Phone Number*"),
    ("country", "🌍 What *Country* do you live in?")
]

class PublicRecognition:
    def __init__(self, bot):
        self.bot = bot

    async def welcome_new_member(self, user: User, chat_id: int):
        welcome_text = (
            f"🎉 Welcome to our community, {self._format_member_mention(user)}! "
            "We're excited to have you among us. Take the Certification Test next to get certifed and unlock your rewards. The deadline is in 29 days."
        )
        await self.bot.send_message(chat_id=chat_id, text=welcome_text, parse_mode="Markdown")

    async def announce_certification(self, user: User, chat_id: int):
        cert_text = (
            f"🎓 Congratulations! {self._format_member_mention(user)} "
            "has just been certified! Please note that here in MFB, referring is OPTIONAL, but personal growth is OBLIGATORY. We're here to grow together."
        )
        await self.bot.send_message(chat_id=chat_id, text=cert_text, parse_mode="Markdown")

    async def announce_tier_achievement(self, user: User, tier: str, chat_id: int):
        first_word = tier.split()[0] if " " in tier else tier
        tier_emoji = {
            "Circle": "🟠",
            "Bridge": "🟡",
            "Clan": "🟢",
            "Tribe": "🔵",
            "Backbone": "🟣"
        }.get(first_word, "🌟")

        achievement_text = (
            f"🏆 Congratulations! {self._format_member_mention(user, tier)} "
            f"is now a *{tier}* {tier_emoji}!"
        )

        max_attempts = 3
        for attempt in range(max_attempts):
            try:
                await self.bot.send_message(chat_id=chat_id, text=achievement_text, parse_mode="Markdown")
                break
            except Exception as e:
                if attempt == max_attempts - 1:
                    logger.error(f"Failed to announce tier for {user.id} after {max_attempts} attempts: {e}")
                await asyncio.sleep(1)

    async def weekly_achievements_report(self, chat_id: int):
        rows = await db_fetchall("""
            SELECT m.user_id, m.username, m.referral_tier, ma.achievement_date
            FROM milestone_achievements ma
            JOIN members m ON ma.user_id = m.user_id
            WHERE ma.achievement_date > datetime('now', '-7 days')
            AND ma.milestone_name = 'tier_achievement'
            AND m.user_id IS NOT NULL AND m.username IS NOT NULL
            ORDER BY CASE
                WHEN m.referral_tier LIKE '%Backbone Legend%' THEN 1
                WHEN m.referral_tier LIKE '%Tribe Master%' THEN 2
                WHEN m.referral_tier LIKE '%Clan Creator%' THEN 3
                WHEN m.referral_tier LIKE '%Bridge Builder%' THEN 4
                WHEN m.referral_tier LIKE '%Circle Builder%' THEN 5
                ELSE 6
            END, ma.achievement_date DESC
        """)

        if not rows:
            return

        report_lines = ["🌟 Let's celebrate our new achievers this week! 🏅\n"]
        for row in rows:
            try:
                user = await self.bot.get_chat(row['user_id'])
                line = f"*{row['referral_tier']}* {self._format_member_mention(user, row['referral_tier'])}!"
                report_lines.append(line)
            except Exception as e:
                logger.error(f"Couldn't fetch user {row['user_id']}: {e}")
                report_lines.append(f"*{row['referral_tier']}* @{row['username']}!")

        report_text = "\n".join(report_lines)
        message = await self.bot.send_message(chat_id=chat_id, text=report_text, parse_mode="Markdown")
        try:
            await self.bot.pin_chat_message(chat_id=chat_id, message_id=message.message_id)
        except Exception as e:
            logger.error(f"Couldn't pin weekly report: {e}")

    async def start_profile_flow(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        async with get_async_db_connection() as db:
            await db.execute("""
                INSERT OR IGNORE INTO profile (user_id) VALUES (?)
            """, (user_id,))
            await db.commit()

        context.user_data["profile_stage"] = 0
        await self.prompt_next_field(update, context)

    async def prompt_next_field(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        stage = context.user_data.get("profile_stage", 0)

        if stage >= len(self.PROFILE_FIELDS):
            await self.mark_profile_completed(update, context)
            return

        key, prompt = self.PROFILE_FIELDS[stage]
        context.user_data["awaiting_field"] = key

        await update.message.reply_text(prompt, parse_mode=ParseMode.MARKDOWN)

    async def handle_profile_response(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        key = context.user_data.get("awaiting_field")

        if not key:
            return

        value = update.message.text.strip()
        context.user_data["awaiting_field"] = None

        try:
            async with get_async_db_connection() as db:
                await db.execute(f"""
                    UPDATE profile SET {key} = ? WHERE user_id = ?
                """, (value, user_id))
                await db.commit()
        except Exception as e:
            logger.error(f"Error updating profile {key}: {e}")
            await update.message.reply_text("❌ Something went wrong. Please try again later.")
            return

        context.user_data["profile_stage"] = context.user_data.get("profile_stage", 0) + 1
        await self.prompt_next_field(update, context)

    async def mark_profile_completed(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        async with get_async_db_connection() as db:
            await db.execute("""
                UPDATE profile SET profile_completed = TRUE WHERE user_id = ?
            """, (user_id,))
            await db.commit()

        # Optional: reward user for completing profile
        # You can insert logic here to update referral bonus, etc.

        await update.message.reply_text("✅ *Profile completed successfully!*", parse_mode=ParseMode.MARKDOWN)      
    
    def _format_member_mention(self, user: User, tier: str = "") -> str:
        title = (tier.split()[0] + " ") if tier else ""
        name = user.first_name.replace('[', '').replace(']', '').replace('(', '').replace(')', '')
        return f"[{title}{name}](tg://user?id={user.id})"

    def register_recognition_handlers(self, app: Application):
        app.add_handlers([
            CommandHandler("my_profile", self.start_profile_flow),
            MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_profile_response)
        ])
