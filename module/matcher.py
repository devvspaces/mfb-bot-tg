import time
from datetime import datetime
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import CommandHandler, ContextTypes, CallbackQueryHandler, Application
from telegram.constants import ParseMode
from core.config import logger
from core.db_utils import db_execute_safe, db_fetchall, db_fetchone, get_async_db_connection

class MatchRequests:
    def __init__(self, db_name: str):
        self.db_name = db_name

    async def is_user_overdue(self, user_id: int) -> bool: 
        row = await db_fetchone(""" SELECT 1 FROM help_agreements WHERE seeker_id = ? AND status = 'accepted' AND repaid_at IS NULL AND deadline_at < strftime('%s','now') LIMIT 1 """, (user_id,)) 
        return bool(row)

    async def buy_request(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        user_id = user.id

        # ✅ Check user tier
        tier_row = await db_fetchone("SELECT tier FROM members WHERE user_id = ?", (user_id,))
        allowed_tiers = {
            "Circle Builder", "Bridge Builder", "Clan Creator", "Tribe Master", "Backbone Legend"
        }

        if not tier_row or tier_row["tier"] not in allowed_tiers:
            await update.message.reply_text(
                "🚫 Only members from the *Bridge Builder* tier upward can use this feature.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        if await self.is_user_overdue(user_id):
            await update.message.reply_text("🚫 You are not allowed to use this feature until you repay your last help.")
            return

        try:
            username = user.username or "NoUsername"

            # Check penalty
            penalty = await db_fetchone("SELECT cooldown_until FROM request_penalties WHERE user_id = ?", (user_id,))
            if penalty and time.time() < penalty["cooldown_until"]:
                await update.message.reply_text("⛔ You are temporarily restricted from using this feature.")
                return

            # Check for existing request
            existing = await db_fetchone("SELECT * FROM match_requests WHERE user_id = ? AND type = 'buy'", (user_id,))
            if existing:
                await update.message.reply_text("⚠️ You already have an active buy request. Use /cancel_buy_request to replace it.")
                return

            # Validate format
            args = " ".join(context.args).strip()
            if not args or "|" not in args:
                await update.message.reply_text(
                    "❗ Format Error:\nUse `/buy_request category | budget`",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

            parts = [p.strip() for p in args.split("|")]
            if len(parts) != 2:
                await update.message.reply_text(
                    "❗ Invalid format. Use: `/buy_request category | budget`",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

            category = parts[0].lower()
            try:
                budget = int(parts[1])
            except ValueError:
                await update.message.reply_text("❗ Budget must be a valid number.")
                return

            await self.save_request(user_id, username, "buy", category, budget=budget)
            await self.match_sell_requests(update, category, budget)

        except Exception as e:
            logger.error(f"[buy_request] Error: {e}")
            await update.message.reply_text("❌ An error occurred. Please try again later.")

    async def sell_request(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        user_id = user.id
        username = user.username or "NoUsername"

        try:
            # ✅ Check tier
            tier_row = await db_fetchone("SELECT tier FROM members WHERE user_id = ?", (user_id,))
            allowed_tiers = {"Bridge Builder", "Clan Creator", "Tribe Master", "Backbone Legend"}

            if not tier_row or tier_row["tier"] not in allowed_tiers:
                await update.message.reply_text(
                    "🚫 Only members from the *Bridge Builder* tier upward can use this feature.",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

            penalty = await db_fetchone("SELECT cooldown_until FROM request_penalties WHERE user_id = ?", (user_id,))
            if penalty and time.time() < penalty["cooldown_until"]:
                await update.message.reply_text("⛔ You are temporarily restricted from using this feature.")
                return

            existing = await db_fetchone("SELECT * FROM match_requests WHERE user_id = ? AND type = 'sell'", (user_id,))
            if existing:
                await update.message.reply_text("⚠️ You already have an active sell request. Use /cancel_sell_request to replace it.")
                return

            args = " ".join(context.args).strip()
            if not args or "|" not in args:
                await update.message.reply_text(
                    "❗ Format Error:\nUse `/sell_request category | description | location | price`",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

            parts = [p.strip() for p in args.split("|")]
            if len(parts) != 4:
                await update.message.reply_text(
                    "❗ Invalid format. Use: `/sell_request category | description | location | price`",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

            category, desc, location, price = parts
            await self.save_request(
                user_id, username, "sell",
                category.lower(),
                price=int(price),
                description=desc[:140],
                location=location[:60]
            )
            await self.match_buy_requests(update, category.lower(), int(price))

        except Exception as e:
            logger.error(f"[sell_request] Error: {e}")
            await update.message.reply_text("❌ An error occurred. Please try again later.")

    async def save_request(self, user_id, username, req_type, category, budget=None, price=None, description=None, location=None):
        now = int(time.time())
        await db_execute_safe(
            """
            INSERT INTO match_requests (user_id, username, type, category, budget, price, description, location, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, username, req_type, category, budget, price, description, location, now)
        )
    
    async def get_user_country(self, user_id: int) -> str:
        async with get_async_db_connection() as db:
            result = await db_fetchone("SELECT country FROM members WHERE user_id = ?", (user_id,))
            return result["country"] if result and result["country"] else "Nigeria"
    
    async def get_user_currency_and_country(self, user_id):
        country = await self.get_user_country(user_id)
        currency_symbol = self.get_currency_symbol_from_country_name(country)
        return currency_symbol, country

    async def match_sell_requests(self, update: Update, category: str, budget: int):
        try:
            user = update.effective_user
            user_id = user.id

            currency_symbol, country = await self.get_user_currency_and_country(user_id)

            # First, prioritize sellers in same country
            matches = await db_fetchall(
                """
                SELECT username, description, location, price FROM match_requests
                JOIN members ON match_requests.user_id = members.user_id
                WHERE type = 'sell' AND category = ? AND price <= ? AND country = ?
                ORDER BY match_requests.created_at ASC
                LIMIT 10
                """,
                (category, budget, country)
            )

            # If no match in same country, fall back to any
            if not matches:
                matches = await db_fetchall(
                    """
                    SELECT username, description, location, price FROM match_requests
                    WHERE type = 'sell' AND category = ? AND price <= ?
                    ORDER BY created_at ASC
                    LIMIT 10
                    """,
                    (category, budget)
                )

            if matches:
                text = "🎯 *Here are your matching deals:*\n\n"
                for m in matches:
                    text += (
                        f"💼 {m['description']} - {currency_symbol}{m['price']}\n"
                        f"📍 {m['location']}\n"
                        f"📬 Contact: @{m['username']}\n\n"
                    )
                await update.message.reply_text(text.strip(), parse_mode=ParseMode.MARKDOWN)
            else:
                await update.message.reply_text("✅ Your request is active. We’ll alert you if a match shows up.")
        except Exception as e:
            logger.error(f"[match_sell_requests] Error: {e}")

    async def match_buy_requests(self, update: Update, category: str, price: int):
        try:
            user = update.effective_user
            user_id = user.id

            currency_symbol, country = await self.get_user_currency_and_country(user_id)

            matches = await db_fetchall(
                """
                SELECT match_requests.username FROM match_requests
                JOIN members ON match_requests.user_id = members.user_id
                WHERE type = 'buy' AND category = ? AND budget >= ? AND country = ?
                ORDER BY match_requests.created_at ASC
                LIMIT 10
                """,
                (category, price, country)
            )

            if not matches:
                matches = await db_fetchall(
                    """
                    SELECT username FROM match_requests
                    WHERE type = 'buy' AND category = ? AND budget >= ?
                    ORDER BY created_at ASC
                    LIMIT 10
                    """,
                    (category, price)
                )

            if matches:
                for buyer in matches:
                    await update.get_bot().send_message(
                        chat_id=buyer["username"],
                        text=(
                            f"🎯 Match found!\nA seller has listed something under *{category}* within your budget.\n"
                            f"📬 Contact: @{user.username or 'NoUsername'} to request photos and close the deal."
                        ),
                        parse_mode=ParseMode.MARKDOWN
                    )
                await update.message.reply_text(f"✅ {len(matches)} interested buyers notified.")
            else:
                await update.message.reply_text("✅ Your request is live. We'll notify you if a match appears.")
        except Exception as e:
            logger.error(f"[match_buy_requests] Error: {e}")


    async def cancel_buy_request(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            user_id = update.effective_user.id
            await db_execute_safe("DELETE FROM match_requests WHERE user_id = ? AND type = 'buy'", (user_id,))
            cooldown = int(time.time()) + 7 * 86400
            await db_execute_safe(
                """
                INSERT INTO request_penalties (user_id, cooldown_until)
                VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET cooldown_until = ?
                """,
                (user_id, cooldown, cooldown)
            )
            await update.message.reply_text("🗑️ Your buy request has been cancelled. You can post again after 7 days.")
        except Exception as e:
            logger.error(f"[cancel_buy_request] Error: {e}")
            await update.message.reply_text("❌ Failed to cancel your buy request.")

    async def cancel_sell_request(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            user_id = update.effective_user.id
            await db_execute_safe("DELETE FROM match_requests WHERE user_id = ? AND type = 'sell'", (user_id,))
            cooldown = int(time.time()) + 7 * 86400
            await db_execute_safe(
                """
                INSERT INTO request_penalties (user_id, cooldown_until)
                VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET cooldown_until = ?
                """,
                (user_id, cooldown, cooldown)
            )
            await update.message.reply_text("🗑️ Your sell request has been cancelled. You can post again after 7 days.")
        except Exception as e:
            logger.error(f"[cancel_sell_request] Error: {e}")
            await update.message.reply_text("❌ Failed to cancel your sell request.")

    async def cleanup_expired_requests(self):
        try:
            cutoff = int(time.time()) - (3 * 86400)
            await db_execute_safe("DELETE FROM match_requests WHERE created_at < ?", (cutoff,))
        except Exception as e:
            logger.error(f"[cleanup_expired_requests] Error: {e}")

    async def my_requests(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            user = update.effective_user
            user_id = user.id
            now = int(time.time())
            cutoff = now - (3 * 86400)

            currency_symbol, _ = await self.get_user_currency_and_country(user_id)

            requests = await db_fetchall(
                """
                SELECT type, category, budget, price, description, location, created_at
                FROM match_requests
                WHERE user_id = ? AND created_at >= ?
                """,
                (user_id, cutoff)
            )

            if not requests:
                await update.message.reply_text("📭 You have no active buy or sell requests.")
                return

            text = "📌 *Your Active Requests:*\n\n"
            for req in requests:
                if req['type'] == 'buy':
                    text += f"🛒 Buy — {req['category']} up to {currency_symbol}{req['budget']}\n"
                elif req['type'] == 'sell':
                    text += (
                        f"💼 Sell — {req['category']} at {currency_symbol}{req['price']}\n"
                        f"📍 {req['location']}\n"
                        f"📝 {req['description']}\n"
                    )
                text += "\n"

            await update.message.reply_text(text.strip(), parse_mode=ParseMode.MARKDOWN)
        except Exception as e:
            logger.error(f"[my_requests] Error: {e}")
            await update.message.reply_text("❌ Could not retrieve your requests.")

    def register_matcher_handlers(self, app: Application):
        app.add_handlers([
            CommandHandler("buy_request", self.buy_request),
            CommandHandler("sell_request", self.sell_request),
            CommandHandler("my_requests", self.my_requests),
            CommandHandler("cancel_buy_request", self.cancel_buy_request),
            CommandHandler("cancel_sell_request", self.cancel_sell_request),
        ])