import asyncio
from datetime import datetime
from telegram import Update
from telegram.ext import CommandHandler, Application, ContextTypes
from telegram.constants import ParseMode
from telegram.helpers import escape_markdown

from core.db_utils import db_fetchall, db_fetchone, db_execute_safe
from core.config import logger, ADMIN_IDS

BATCH_SIZE = 30
DELAY_SECONDS = 1.5

class BroadcastSystem:
    SEGMENT_QUERIES = {
        "all": "SELECT DISTINCT user_id FROM user_interactions WHERE user_id IS NOT NULL",
        "paid": "SELECT user_id FROM members WHERE subscription_status = 'paid'",
        "certified": "SELECT user_id FROM members WHERE certified = 1",
        "untiered": "SELECT user_id FROM members WHERE certified = 1 AND (tier IS NULL OR tier = '')",
        "circle": "SELECT user_id FROM members WHERE tier = 'circle_builder'",
        "bridge": "SELECT user_id FROM members WHERE tier = 'bridge_builder'",
        "clan": "SELECT user_id FROM members WHERE tier = 'clan_creator'",
        "tribe": "SELECT user_id FROM members WHERE tier = 'tribe_master'",
        "legend": "SELECT DISTINCT helper_id AS user_id FROM help_agreements",
        "seekers": "SELECT DISTINCT seeker_id AS user_id FROM help_agreements WHERE status = 'accepted'",
        "helpers": "SELECT DISTINCT helper_id AS user_id FROM help_agreements WHERE status = 'accepted'",
        "sellers": "SELECT DISTINCT user_id FROM match_requests WHERE type = 'sell'",
        "buyers": "SELECT DISTINCT user_id FROM match_requests WHERE type = 'buy'",
        "sb": "SELECT DISTINCT user_id FROM match_requests WHERE type IN ('buy', 'sell')",
        "sh": "SELECT DISTINCT seeker_id AS user_id FROM help_agreements WHERE status = 'accepted' UNION SELECT DISTINCT helper_id AS user_id FROM help_agreements WHERE status = 'accepted'",
        "overdue": "SELECT seeker_id AS user_id FROM help_agreements WHERE status = 'accepted' AND deadline_at < strftime('%s','now')",
        "low_cred": "SELECT seeker_id AS user_id FROM help_agreements WHERE status = 'accepted' AND deadline_at < strftime('%s','now') GROUP BY seeker_id HAVING COUNT() > 0",
        "matched": "SELECT DISTINCT user_id FROM match_requests WHERE user_id IN (SELECT DISTINCT user_id FROM match_requests WHERE category IN (SELECT category FROM match_requests GROUP BY category HAVING COUNT() > 1))"
    }

    SEGMENT_INFO = {
        "all": "All bot users",
        "paid": "Paid subscribers",
        "certified": "Certified members",
        "untiered": "Certified but not yet tiered",
        "circle": "Circle Builders",
        "bridge": "Bridge Builders",
        "clan": "Clan Creators",
        "tribe": "Tribe Masters",
        "legend": "Backbone Legends",
        "seekers": "Members currently receiving help",
        "helpers": "Members currently awaiting repayment",
        "sellers": "Members with active sell requests",
        "buyers": "Members with active buy requests",
        "sb": "Sellers & Buyers (active only)",
        "sh": "Seekers & Helpers (active only)",
        "overdue": "Seekers overdue on repayment",
        "low_cred": "Members with negative credibility",
        "matched": "Members who have been matched recently"
    }

    def __init__(self):
        pass

    async def broadcast_to(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if user.id not in ADMIN_IDS:
            await update.message.reply_text("⛔ You are not authorized to use this command.")
            return

        if len(context.args) < 2:
            await update.message.reply_text("❗ Usage: /broadcast_to <segment> <message>")
            return

        segment = context.args[0].lower()
        message = " ".join(context.args[1:])

        if segment not in self.SEGMENT_QUERIES:
            await update.message.reply_text("❌ Invalid segment. Use /segments to see the list.")
            return

        try:
            users = await db_fetchall(self.SEGMENT_QUERIES[segment])
            if not users:
                await update.message.reply_text(f"No users found in segment: {segment}")
                return

            success, failed = 0, 0
            escaped_message = escape_markdown(message, version=2)

            for i in range(0, len(users), BATCH_SIZE):
                batch = users[i:i + BATCH_SIZE]
                for row in batch:
                    try:
                        await context.bot.send_message(chat_id=row["user_id"], text=escaped_message, parse_mode=ParseMode.MARKDOWN_V2)
                        success += 1
                    except Exception:
                        try:
                            await context.bot.send_message(chat_id=row["user_id"], text=message)
                            success += 1
                        except Exception as e:
                            logger.warning(f"[broadcast_to] Failed to send to {row['user_id']}: {e}")
                            failed += 1
                await asyncio.sleep(DELAY_SECONDS)

            await update.message.reply_text(f"✅ Sent to {success} users. ❌ Failed: {failed}")

        except Exception as e:
            logger.error(f"[broadcast_to] Error: {e}")
            await update.message.reply_text("❌ Broadcast failed.")

    async def list_segments(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        if user.id not in ADMIN_IDS:
            return

        lines = ["📊 *Broadcast Segments*\nUse with `/broadcast_to <segment>`:\n"]
        for key, label in self.SEGMENT_INFO.items():
            try:
                result = await db_fetchone(f"SELECT COUNT(*) as total FROM ({self.SEGMENT_QUERIES[key]})")
                count = result["total"] if result else 0
            except Exception:
                count = "-"
            lines.append(f"• `{key}` → {label} ({count})")

        await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN)

    async def my_pulse(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id

        rows = await db_fetchall(
            "SELECT score, DATE(submitted_at) as date FROM pulse_check WHERE user_id = ? ORDER BY submitted_at DESC LIMIT 5",
            (user_id,)
        )

        if not rows:
            await update.message.reply_text("🧘 You haven’t submitted any weekly pulse scores yet.")
            return

        lines = [f"📈 *Your Last {len(rows)} Pulse Scores:*"]
        for row in rows:
            emoji = "😟😐🙂😊😁"[min(max(row['score'] - 1, 0), 4)]
            lines.append(f"• {row['date']}: {emoji} ({row['score']}/5)")

        await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.MARKDOWN)

    async def record_pulse(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        try:
            if not context.args:
                await update.message.reply_text("❗Usage: /pulse <score from 1–5>")
                return

            score = int(context.args[0])
            if score < 1 or score > 5:
                raise ValueError

            await db_execute_safe(
                "INSERT INTO pulse_check (user_id, score) VALUES (?, ?)",
                (user.id, score)
            )
            await update.message.reply_text("✅ Your weekly pulse has been recorded. Thank you!")

        except ValueError:
            await update.message.reply_text("❌ Score must be a number between 1 and 5.")
        except Exception as e:
            logger.error(f"[record_pulse] Error: {e}")
            await update.message.reply_text("❌ Failed to save your response. Try again later.")

    async def pulse_summary(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_user.id not in ADMIN_IDS:
            return

        row = await db_fetchone("""
            SELECT ROUND(AVG(score), 2) AS avg_score, COUNT(*) as total
            FROM pulse_check
            WHERE submitted_at >= datetime('now', '-7 days')
        """)
        if not row or row["total"] == 0:
            await update.message.reply_text("No pulse data submitted this week yet.")
            return

        emoji = "😟😐🙂😊😁"[min(max(round(row["avg_score"]) - 1, 0), 4)]
        await update.message.reply_text(
            f"📊 *Pulse Summary This Week:*\n\n"
            f"• Total submissions: {row['total']}\n"
            f"• Average score: {emoji} ({row['avg_score']}/5)",
            parse_mode=ParseMode.MARKDOWN
        )

    def register_broadcast_handlers(self, app: Application):
        app.add_handler(CommandHandler("broadcast_to", self.broadcast_to))
        app.add_handler(CommandHandler("segments", self.list_segments))
        app.add_handler(CommandHandler("pulse", self.record_pulse))
        app.add_handler(CommandHandler("my_pulse", self.my_pulse))
        app.add_handler(CommandHandler("pulse_summary", self.pulse_summary))