#module/transfer.py

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup 
from telegram.ext import ContextTypes, CommandHandler, CallbackQueryHandler, MessageHandler, filters 
from telegram.constants import ParseMode 
from datetime import datetime, timedelta 
import time

from core.db_utils import get_async_db_connection, db_fetchone, db_fetchall
from core.config import logger, ADMIN_IDS 
from module.payment import PaymentProcessor

class AccountTransfer:
    def __init__(self):
        self.payment_processor = PaymentProcessor()

    async def initiate_transfer_request(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        new_user_id = user.id
        new_username = user.username

        try:
            await self.process_expired_transfers(context)

            async with get_async_db_connection() as db:
                # Validate new account must be certified
                new_account = await db_fetchone("""
                    SELECT is_certified, referrer_username FROM members
                    WHERE user_id = ?
                """, (new_user_id,))

                if not new_account or not new_account["is_certified"]:
                    await update.message.reply_text("❌ You must be a certified member to request a transfer.")
                    return

                # Check if this new account already submitted a request
                existing = await db_fetchone("""
                    SELECT 1 FROM pending_account_transfers
                    WHERE new_user_id = ? AND status = 'pending'
                """, (new_user_id,))

                if existing:
                    await update.message.reply_text("ℹ️ You already have a pending transfer request.")
                    return

                # Prompt for old username or user ID
                await update.message.reply_text(
                    "👤 Please reply with the *old username or user ID* you want to take over.",
                    parse_mode=ParseMode.MARKDOWN
                )
                context.user_data["awaiting_old_account"] = True

        except Exception as e:
            logger.error(f"[initiate_transfer_request] Error: {e}")
            await update.message.reply_text("❌ Something went wrong while initiating your transfer request.")

    async def handle_old_account_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.user_data.get("awaiting_old_account"):
            return

        context.user_data["awaiting_old_account"] = False
        old_input = update.message.text.strip("@ ")

        async with get_async_db_connection() as db:
            # Look up by username or ID
            old_member = await db_fetchone("""
                SELECT user_id, username, etc_fee FROM members
                WHERE username = ? OR user_id = ?
            """, (old_input, old_input))

            if not old_member:
                await update.message.reply_text("❌ Old account not found.")
                return

            old_user_id = old_member["user_id"]
            etc_fee = old_member["etc_fee"]

            # Confirm referrer match
            new_user_id = update.effective_user.id
            new_ref = await db_fetchone("SELECT referrer_username FROM members WHERE user_id = ?", (new_user_id,))
            old_ref = await db_fetchone("SELECT referrer_username FROM members WHERE user_id = ?", (old_user_id,))
            if not new_ref or not old_ref or new_ref["referrer_username"] != old_ref["referrer_username"]:
                await update.message.reply_text("❌ Referrer mismatch. You cannot take over this account.")
                return

            # Count given history
            given_count_row = await db_fetchone("""
                SELECT COUNT(*) as total FROM help_agreements WHERE helper_id = ? AND status = 'confirmed'
            """, (old_user_id,))
            given_count = given_count_row["total"] if given_count_row else 0

            if given_count == 0:
                await update.message.reply_text("❌ This account has no transfer value.")
                return

            fee = int(0.10 * etc_fee * given_count)
            context.user_data["old_user_id"] = old_user_id
            context.user_data["transfer_fee"] = fee

            # Generate payment link
            payment_link = await self.payment_processor.generate_payment_link(
                user_id=new_user_id,
                amount=fee,
                purpose="account_transfer",
                context=context
            )

            await update.message.reply_text(
                f"💳 *Transfer Fee: {fee:,} USDT*\nPlease pay using the button below to proceed.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("Pay Now", url=payment_link)],
                    [InlineKeyboardButton("✅ I've Paid", callback_data="confirm_transfer_payment")]
                ]),
                parse_mode=ParseMode.MARKDOWN
            )

    async def handle_transfer_payment_confirmation(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        new_user_id = query.from_user.id
        old_user_id = context.user_data.get("old_user_id")
        fee = context.user_data.get("transfer_fee")

        tx_ref = f"MFB_{new_user_id}_account_transfer_{int(time.time())}"
        verified = await self.payment_processor.verify_payment(tx_ref)

        if not verified:
            await query.edit_message_text("❌ Payment not verified yet. Try again shortly.")
            return

        async with get_async_db_connection() as db:
            await db.execute("""
                INSERT INTO pending_account_transfers (old_user_id, new_user_id, fee_paid, requested_at, expires_at, status)
                VALUES (?, ?, ?, datetime('now'), datetime('now', '+14 days'), 'pending')
            """, (old_user_id, new_user_id, fee))
            await db.commit()

        # Notify referrer and admin
        ref_row = await db_fetchone("SELECT referrer_username FROM members WHERE user_id = ?", (new_user_id,))
        ref_username = ref_row["referrer_username"] if ref_row else "Unknown"

        message = (
            f"🔄 *Account Transfer Request*\n\n"
            f"Old ID: {old_user_id}\n"
            f"New ID: {new_user_id} (@{query.from_user.username})\n"
            f"Referrer: @{ref_username}\n\n"
            f"If this request is not declined within 14 days, it will be auto-approved."
        )

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Decline", callback_data=f"decline_transfer:{old_user_id}:{new_user_id}")]
        ])

        # Send to first admin if available
        if ADMIN_IDS:
            await context.bot.send_message(chat_id=ADMIN_IDS[0], text=message, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
        
        # Send to referrer if available
        if ref_username and ref_username != "Unknown":
            try:
                await context.bot.send_message(chat_id=f"@{ref_username}", text=message, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)
            except Exception as e:
                logger.warning(f"Could not send message to referrer @{ref_username}: {e}")

        await query.edit_message_text("✅ Transfer request submitted. Awaiting decision from your referrer or an admin.")

    async def process_expired_transfers(self, context: ContextTypes.DEFAULT_TYPE):
        try:
            async with get_async_db_connection() as db:
                expired_transfers = await db_fetchall("""
                    SELECT old_user_id, new_user_id FROM pending_account_transfers
                    WHERE status = 'pending' AND expires_at <= datetime('now')
                """)

                for row in expired_transfers:
                    old_id = row["old_user_id"]
                    new_id = row["new_user_id"]

                    # Perform transfer
                    await db.execute("""
                        UPDATE members SET user_id = ?, username = (
                            SELECT username FROM members WHERE user_id = ?
                        ) WHERE user_id = ?
                    """, (new_id, new_id, old_id))

                    await db.execute("DELETE FROM members WHERE user_id = ?", (new_id,))
                    await db.execute("""
                        UPDATE pending_account_transfers
                        SET status = 'approved'
                        WHERE old_user_id = ? AND new_user_id = ?
                    """, (old_id, new_id))
                    await db.commit()

        except Exception as e:
            logger.error(f"[process_expired_transfers] Error: {e}", exc_info=True)

    def register_transfer_handlers(self, app):
        app.add_handler(CommandHandler("transfer_account", self.initiate_transfer_request))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_old_account_input))
        app.add_handler(CallbackQueryHandler(self.handle_transfer_payment_confirmation, pattern="^confirm_transfer_payment$"))