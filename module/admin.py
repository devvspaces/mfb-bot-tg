# module/admin.py
import re
import time
from typing import Any

import aiosqlite
from telegram import Bot, Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import ContextTypes, CallbackQueryHandler, Application, CommandHandler, MessageHandler, filters
from telegram.helpers import escape_markdown
from telegram.constants import ParseMode

from core.config import DB_NAME, ADMIN_IDS, SUPPORT_GROUP_ID, logger
from core.db_utils import db_execute_safe, db_fetchone

class AdminCommands:
    def __init__(self, bot: Bot, admin_chat_id: int):
        self.bot = bot
        self.admin_chat_id = admin_chat_id
        self.allowed_rank = "Backbone Legend"

    async def can_apply_for_admin_team(self, user_id: int) -> bool:
        row = await db_fetchone("SELECT tier FROM members WHERE user_id = ?", (user_id,))
        return bool(row and row["tier"] == self.allowed_rank)

    async def join_admin_team(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        user_id = user.id
        full_name = user.full_name
        username = user.username or "NoUsername"

        if not await self.can_apply_for_admin_team(user_id):
            await update.message.reply_text(
                "🚫 Only *Backbone Legends* can apply to join the admin team.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        existing = await db_fetchone("SELECT * FROM admin_applications WHERE user_id = ?", (user_id,))
        if existing:
            await update.message.reply_text("📌 You’ve already applied to join the admin team.\nWe’ll get back to you after review.")
            return

        await db_execute_safe(
            """
            INSERT INTO admin_applications (user_id, full_name, username, status, applied_at)
            VALUES (?, ?, ?, ?, strftime('%s','now'))
            """,
            (user_id, full_name, username, "pending")
        )

        await update.message.reply_text(
            "✅ Application submitted!\n\n"
            "Your request to join the admin team has been received. We’ll review your MFB contribution and notify you shortly.",
            parse_mode=ParseMode.MARKDOWN
        )

        try:
            await context.bot.send_message(
                chat_id=SUPPORT_GROUP_ID,
                text=(
                    f"📬 *New Admin Application*\n"
                    f"👤 {escape_markdown(full_name)} (@{escape_markdown(username)})\n"
                    f"🏅 Tier: {self.allowed_rank}\n"
                    f"📝 Status: Pending"
                ),
                parse_mode=ParseMode.MARKDOWN_V2
            )
        except Exception as e:
            logger.error(f"Notification error: {e}")

    async def report(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        reason = " ".join(context.args) if context.args else "No additional details."
        reply = update.message.reply_to_message

        if not reply or not reply.text:
            await update.message.reply_text("⚠️ You must reply to the message of the person you're reporting.")
            return

        match = re.search(r"user_(\d+)", reply.text)
        if not match:
            await update.message.reply_text("⚠️ Could not identify the reported user.")
            return

        reported_id = int(match.group(1))
        now = int(time.time())

        await db_execute_safe("""
            INSERT INTO member_reports (reporter_id, reported_id, reason, timestamp)
            VALUES (?, ?, ?, ?)
        """, (user.id, reported_id, reason, now))

        suspension = now + 365 * 86400
        await db_execute_safe("INSERT OR REPLACE INTO request_penalties (user_id, cooldown_until) VALUES (?, ?)", (user.id, suspension))
        await db_execute_safe("INSERT OR REPLACE INTO request_penalties (user_id, cooldown_until) VALUES (?, ?)", (reported_id, suspension))

        await context.bot.send_message(chat_id=user.id, text="📩 Your report has been received. Support will review it shortly.")
        await context.bot.send_message(chat_id=reported_id, text="🚨 You've been reported. Access to referrals and post requests is paused pending review.")

        buttons = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ Valid", callback_data=f"report_valid:{user.id}:{reported_id}"),
                InlineKeyboardButton("❌ False", callback_data=f"report_false:{user.id}:{reported_id}")
            ]
        ])

        await context.bot.send_message(
            chat_id=SUPPORT_GROUP_ID,
            text=(
                f"🚨 *Member Report Received*\n\n"
                f"*From:* @{escape_markdown(user.username or 'N/A')} (ID: `{user.id}`)\n"
                f"*Against:* `{reported_id}`\n"
                f"*Reason:* `{escape_markdown(reason)}`\n\n"
                f"`user_{reported_id}`"
            ),
            parse_mode=ParseMode.MARKDOWN_V2,
            reply_markup=buttons
        )

    async def handle_report_action(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()

        try:
            data = query.data
            if not re.match(r"^report_(valid|false):\d+:\d+$", data):
                await query.edit_message_text("⚠️ Invalid report action format.")
                return

            action, reporter_id, reported_id = data.split(":")
            reporter_id = int(reporter_id)
            reported_id = int(reported_id)
            admin_id = query.from_user.id
            now = int(time.time())

            if action == "report_valid":
                await db_execute_safe("UPDATE member_reports SET is_valid = 1 WHERE reporter_id = ? AND reported_id = ?", (reporter_id, reported_id))
                await db_execute_safe("INSERT INTO admin_actions (admin_id, action_type, target_user_id, timestamp) VALUES (?, ?, ?, ?)", (admin_id, 'valid', reported_id, now))
                await db_execute_safe("INSERT INTO request_penalties (user_id, cooldown_until) VALUES (?, ?)", (reported_id, now + 30*86400))
                referrer = await db_fetchone("SELECT referrer_id FROM members WHERE user_id = ?", (reported_id,))
                if referrer and referrer.get('referrer_id'):
                    await db_execute_safe("INSERT INTO request_penalties (user_id, cooldown_until) VALUES (?, ?)", (referrer['referrer_id'], now + 7*86400))
                await query.edit_message_text("✅ Marked as valid. Defaulter and referrer penalized.")

            elif action == "report_false":
                await db_execute_safe("UPDATE member_reports SET is_false = 1 WHERE reporter_id = ? AND reported_id = ?", (reporter_id, reported_id))
                await db_execute_safe("INSERT INTO admin_actions (admin_id, action_type, target_user_id, timestamp) VALUES (?, ?, ?, ?)", (admin_id, 'false', reporter_id, now))
                await db_execute_safe("INSERT INTO request_penalties (user_id, cooldown_until) VALUES (?, ?)", (reporter_id, now + 30*86400))
                await query.edit_message_text("❌ Marked as false. Reporter penalized.")
        except Exception as e:
            logger.error(f"[handle_report_action] Error: {e}")
            await query.edit_message_text("⚠️ Something went wrong processing this action.")

    async def forward_reply_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        message = update.message
        if not message.reply_to_message:
            return

        match = re.search(r"user_(\d+)", message.reply_to_message.text or "")
        if not match:
            return

        target_user_id = int(match.group(1))
        try:
            await context.bot.send_message(
                chat_id=target_user_id,
                text=f"📬 *Admin Reply:*\n\n{escape_markdown(message.text)}",
                parse_mode=ParseMode.MARKDOWN_V2
            )
            await message.reply_text("✅ Reply sent to user.")
        except Exception as e:
            logger.error(f"Could not forward admin reply to {target_user_id}: {e}")
            await message.reply_text("❌ Failed to send reply.")

    async def revoke_action(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        admin_id = update.effective_user.id
        try:
            last_action = await db_fetchone("SELECT * FROM admin_actions WHERE admin_id = ? ORDER BY timestamp DESC LIMIT 1", (admin_id,))
            if not last_action:
                await update.message.reply_text("ℹ️ No previous action found.")
                return

            target_id = last_action['target_user_id']
            await db_execute_safe("DELETE FROM request_penalties WHERE user_id = ?", (target_id,))
            await db_execute_safe("DELETE FROM admin_actions WHERE id = ?", (last_action['id'],))
            await update.message.reply_text("🔁 Last admin action has been revoked.")
        except Exception as e:
            logger.error(f"[revoke_action] Error: {e}")
            await update.message.reply_text("⚠️ Could not revoke last action.")

    def register_admin_handlers(self, app: Application):
        app.add_handler(CommandHandler("report", self.report))
        app.add_handler(CommandHandler("revoke_action", self.revoke_action))
        app.add_handler(CommandHandler("join_admin_team", self.join_admin_team))
        app.add_handler(CallbackQueryHandler(self.handle_report_action, pattern=r"^report_(valid|false):\d+:\d+$"))
        app.add_handler(MessageHandler(filters.REPLY, self.forward_reply_handler))
