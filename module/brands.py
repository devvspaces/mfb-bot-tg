# module/brands.py
import random
import time
from io import StringIO
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import ContextTypes, CommandHandler, CallbackQueryHandler
from telegram.helpers import escape_markdown

from core.db_utils import db_execute_safe, db_fetchall, db_fetchone
from core.config import ADMIN_IDS
from core.tg_utils import is_bot_admin, is_group_admin
from module.payment import PaymentProcessor

DEAL_EXPIRY_DAYS = 30

class BrandDeals:
    def __init__(self, group_id: int, payment_processor: PaymentProcessor):
        """Initialize the BrandDeals module with necessary dependencies."""
        self.group_id = group_id
        self.payment_processor: PaymentProcessor = payment_processor

    async def _get_user_country(self, user_id: int) -> str | None:
        user_data = await db_fetchone("SELECT country FROM users WHERE user_id = ?", (user_id,))
        return user_data["country"] if user_data else None

    async def _validate_and_parse_deal_args(self, args: list[str]) -> tuple[str, str, str] | None:
        if len(args) < 3:
            return None
        parts = " ".join(args).split("|")
        if len(parts) < 3:
            return None

        title, description, link = (part.strip() for part in parts[:3])
        return title, description, link

    async def post_deal(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id

        if not (is_bot_admin(user_id) or await is_group_admin(update, context)):
            await update.message.reply_text("\u26d4 You are not authorized to post deals.")
            return

        parsed = await self._validate_and_parse_deal_args(context.args)
        if not parsed:
            await update.message.reply_text(
                "\u2757 Please separate title, description, and link using `|`.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        title, description, link = parsed
        expires_at = int(time.time()) + DEAL_EXPIRY_DAYS * 86400
        country = None

        if not is_bot_admin(user_id):
            country = await self._get_user_country(user_id)

        await db_execute_safe("""
            INSERT INTO partner_deals (title, description, link, impressions, clicks, expires_at, posted_by, country)
            VALUES (?, ?, ?, 0, 0, ?, ?, ?)
        """, (title, description, link, expires_at, user_id, country))

        await update.message.reply_text("\u2705 Deal successfully posted!")

    async def view_deals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        country = await self._get_user_country(user_id)

        rows = await db_fetchall("""
            SELECT id, title, description, link FROM partner_deals
            WHERE expires_at > ? AND country = ?
            ORDER BY id DESC LIMIT 5
        """, (int(time.time()), country))

        if not rows:
            await update.message.reply_text("\ud83d\ude14 No current deals for your country.")
            return

        text = "*🎯 Partner Deals For You:*\n\n"
        for row in rows:
            title = escape_markdown(row["title"], version=2)
            desc = escape_markdown(row["description"], version=2)
            link = row["link"]
            text += f"• *{title}*\n_{desc}_\n[Open Deal]({link})\n\n"

        await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)

    async def deal_insights(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id

        if not context.args:
            await update.message.reply_text("\u2757 Usage: /deal_insights <deal_id>")
            return

        try:
            deal_id = int(context.args[0])
            deal = await db_fetchone(
                "SELECT title, impressions, clicks, posted_by FROM partner_deals WHERE id = ?",
                (deal_id,)
            )

            if not deal:
                await update.message.reply_text("❌ Deal not found.")
                return

            # Ensure 'deal' behaves like a dict
            title = deal["title"]
            impressions = deal["impressions"]
            clicks = deal["clicks"]
            posted_by = deal["posted_by"]

            if posted_by != user_id and user_id not in ADMIN_IDS:
                await update.message.reply_text("⛔ You are not authorized to view insights for this deal.")
                return

            ctr = f"CTR: {round(clicks / impressions * 100, 1)}%" if impressions else "CTR: 0%"
            escaped_title = escape_markdown(title, version=2)

            await update.message.reply_text(
                f"📊 *Insights for:* {escaped_title}\n"
                f"Impressions: {impressions}\n"
                f"Clicks: {clicks}\n"
                f"{ctr}",
                parse_mode=ParseMode.MARKDOWN_V2
            )

        except ValueError:
            await update.message.reply_text("❗ Invalid ID.")


    async def get_random_deal_snippet(self) -> str:
        now = int(time.time())
        deals = await db_fetchall("SELECT id, title, description, link FROM partner_deals WHERE expires_at > ?", (now,))
        if not deals:
            return ""

        deal = random.choice(deals)
        await db_execute_safe("UPDATE partner_deals SET impressions = impressions + 1 WHERE id = ?", (deal['id'],))

        title = escape_markdown(deal['title'], version=2)
        desc = escape_markdown(deal['description'], version=2)
        return f"\ud83c\udf1f *Partner Deal:* [{title}]({deal['link']}) — {desc}"

    async def track_click(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()

        parts = query.data.split(":")
        if len(parts) != 2 or not parts[1].isdigit():
            return

        await db_execute_safe("UPDATE partner_deals SET clicks = clicks + 1 WHERE id = ?", (int(parts[1]),))

    async def remove_deal(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id

        if user_id not in ADMIN_IDS:
            await update.message.reply_text("\u26d4 You are not authorized to remove deals.")
            return

        if not context.args:
            await update.message.reply_text("\u2757 Usage: /remove_deal <deal_id>")
            return

        try:
            deal_id = int(context.args[0])
            await db_execute_safe("DELETE FROM partner_deals WHERE id = ?", (deal_id,))
            await update.message.reply_text("\ud83d\uddd1\ufe0f Deal removed successfully.")
        except ValueError:
            await update.message.reply_text("\u2757 Invalid ID.")

    def register_brand_deal_handlers(self, app):
        # Instance should be created elsewhere with proper dependencies
        app.add_handler(CommandHandler("post_deal", self.post_deal))
        app.add_handler(CommandHandler("view_deals", self.view_deals))
        app.add_handler(CommandHandler("remove_deal", self.remove_deal))
        app.add_handler(CommandHandler("deal_insights", self.deal_insights))
        app.add_handler(CallbackQueryHandler(self.track_click, pattern=r"^click:\d+$"))
