# module/renewal.py
# Standard library
from datetime import datetime

# Third-party
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update
)

# Intra-project imports
from core.db_utils import db_fetchone, get_system_owner_username
from telegram.constants import ParseMode
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    Application,
    ContextTypes
)

# Intra-project
from core.config import PRIVATE_GROUP_INVITE_LINK, logger
from core.db_utils import get_async_db_connection
from module.payment import PaymentProcessor
from module.referral import ReferralSystem

class RenewalFlow:
    def __init__(self, group_id: int, referral_system: ReferralSystem, payment_processor: PaymentProcessor):
        """Handle renewals with bot access and group context"""
        self.group_id = group_id
        self.payment_processor: PaymentProcessor = payment_processor
        self.referral_system: ReferralSystem = referral_system  # Explicit type hint

    async def is_user_overdue(self, user_id: int) -> bool: 
        row = await db_fetchone(""" SELECT 1 FROM help_agreements WHERE seeker_id = ? AND status = 'accepted' AND repaid_at IS NULL AND deadline_at < strftime('%s','now') LIMIT 1 """, (user_id,)) 
        return bool(row)
    
    async def renew(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Initializes renewal context and immediately triggers the renewal flow"""
        user_id = update.effective_user.id

        async with get_async_db_connection() as db:
            async with db.execute("SELECT status FROM members WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()

        if not row or row[0] != "active":
            await update.message.reply_text("❌ You must be an active member to request a renewal.")
            return

        if await self.is_user_overdue(user_id):
            await update.message.reply_text(
                "⛔ You have overdue help repayments. Please repay your pending agreement before renewing."
            )
            return

        context.user_data['renewal_mode'] = True
        await self._start_renewal(update, context)
    
    async def _start_renewal(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Trigger ETC fee selection for renewal"""
        if not context.user_data.get("renewal_mode"):
            await update.message.reply_text("⚠️ Please send /renew first to begin.")
            return
    
        await self.prompt_referrer(update, context)

    async def prompt_referrer(self, update: Update, context: ContextTypes.DEFAULT_TYPE):    
        text = (
            "*Step 1 of 5 – Referrer Verification*\n\n"
            "Please enter the *Telegram Username* of your referrer (without the @ symbol).\n\n"
            "✅ If you're keeping your current referrer, just re-enter their username.\n"
            "✅ If you're switching to a new one, ensure they are certified and not someone you've referred or their referral.\n"
            "❌ Invalid or ineligible entries will be rejected."
        )
        context.user_data['awaiting_referrer'] = True
    
        if update.callback_query:
            await update.callback_query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
        elif update.message:
            await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
    
    async def handle_referrer_input(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user = update.effective_user
        text = update.message.text.strip()
        referrer = text.strip("@ ").lower()
    
        try:
            async with get_async_db_connection() as db:
                # Fetch current referrer
                existing_ref_row = await db_fetchone(
                    "SELECT referrer_username FROM members WHERE user_id = ?",
                    (user.id,)
                )
                existing_ref = (existing_ref_row or {}).get("referrer_username")
    
                if existing_ref and existing_ref.lower() == referrer:
                    # User is retaining existing referrer
                    await update.message.reply_text(
                        "✅ Your existing referrer has been retained.",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    context.user_data['referrer_username'] = existing_ref
                    context.user_data['awaiting_referrer'] = False
                    await self.prompt_etc_fee(update, context)
                    return
    
                # Fetch potential new referrer
                ref_row = await db_fetchone("""
                    SELECT user_id, username FROM members 
                    WHERE username = ? AND is_certified = 1
                """, (referrer,))
                
                if not ref_row:
                    logger.warning(f"User {user.id} entered invalid or uncertified referrer: {referrer}")
                    await update.message.reply_text(
                        "❌ *Invalid Referrer*\n\n"
                        "Ensure:\n1. Correct username\n2. Certified member\n3. Not your downline.",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    return
    
                referrer_id = ref_row["user_id"]
                actual_referrer_username = ref_row["username"]
    
                if referrer_id == user.id:
                    await update.message.reply_text("❌ You cannot refer yourself.")
                    return
    
                # Prevent choosing a referral (downline) as referrer
                referral_check = await db_fetchone("""
                    SELECT 1 FROM members 
                    WHERE user_id = ? AND referrer_id = ?
                """, (referrer_id, user.id))
                if referral_check:
                    await update.message.reply_text("❌ You cannot pick your referral or their referral as your referrer.")
                    return
    
                # ✅ Allow system owner with limits
                system_owner_username = await get_system_owner_username()
                if actual_referrer_username.lower() == (system_owner_username or "").lower():
                    count_row = await db_fetchone("""
                        SELECT COUNT(*) FROM members WHERE referrer_username = ?
                    """, (system_owner_username,))
                    if count_row and count_row["COUNT(*)"] >= 5:
                        await update.message.reply_text(
                            "🚫 *System Owner Invite Limit Reached* — Please choose a different referrer.",
                            parse_mode=ParseMode.MARKDOWN
                        )
                        return
                    context.user_data['no_referral_bonus'] = True
    
                # ✅ Save new referrer
                await db.execute("""
                    UPDATE members SET referrer_id = ?, referrer_username = ?
                    WHERE user_id = ?
                """, (referrer_id, actual_referrer_username, user.id))
                await db.commit()
    
                context.user_data['referrer_username'] = actual_referrer_username
                context.user_data['awaiting_referrer'] = False
    
                await update.message.reply_text(
                    f"✅ Referrer updated to @{actual_referrer_username}",
                    parse_mode=ParseMode.MARKDOWN
                )
                await self.prompt_etc_fee(update, context)
    
        except Exception as e:
            logger.error(f"Error validating referrer: {str(e)}", exc_info=True)
            await update.message.reply_text(
                "❌ *Verification Error*\nPlease try again later.",
                parse_mode=ParseMode.MARKDOWN
            )
    
    async def prompt_etc_fee(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        text = (
            "*Step 2 of 5 – 💼 Renew Your ETC Fee (Entrance, Training & Certification)*\n\n"
            "• 🔁 This renewal resets your subscription for another full year.\n"
            "*💡 You may increase or decrease your ETC Fee, depending on your current need or affordability.*\n\n"
            "👇 *Select your ETC Fee amount below:*"
        )
    
        logger.info(f"Prompted ETC Fee for user {update.effective_user.id}")
        context.user_data['awaiting_etc_fee'] = True
    
        fee_options = [5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        buttons = [[InlineKeyboardButton(f"{fee} USDT", callback_data=f"etc_fee_{fee}")] for fee in fee_options]
        markup = InlineKeyboardMarkup(buttons)
    
        if update.callback_query:
            await update.callback_query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
        else:
            await update.message.reply_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    
    async def handle_renewal_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle renewal fee selected by user and generate payment link."""
        query = update.callback_query
        await query.answer()
    
        user_id = update.effective_user.id
    
        if not context.user_data.get("awaiting_renewal_fee"):
            logger.warning(f"Ignored renewal fee selection because awaiting_renewal_fee is False for {user_id}")
            return
    
        try:
            fee_str = query.data.split("_")[-1]
            amount = int(fee_str)
    
            context.user_data['renewal_fee'] = amount
            context.user_data['awaiting_renewal_fee'] = False
    
            logger.info(f"Renewal fee selected by user {user_id}: {amount} USDT")
    
            # 🧾 Generate payment link
            payment_link = await self.payment_processor.generate_payment_link(
                user_id=user_id,
                amount=amount,
                purpose="renewal",
                context=context
            )
    
            if not payment_link:
                await query.edit_message_text("❌ Failed to generate payment link. Please try again.")
                return
    
            message = (
                f"*Membership Renewal – Step 3/5*\n\n"
                f"🔄 *Renewal Fee:* {amount:,.2f} USDT\n\n"
                f"Click below to pay via Flutterwave and complete your renewal:"
            )
    
            buttons = [
                [InlineKeyboardButton("💳 Pay Now", url=payment_link)],
                [InlineKeyboardButton("✅ I've Paid", callback_data="check_renewal_status")]
            ]
    
            await query.edit_message_text(
                text=message,
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.MARKDOWN
            )
    
        except Exception as e:
            logger.error(f"Renewal fee selection error (user {user_id}): {e}", exc_info=True)
            await query.edit_message_text("❌ An error occurred. Please try again.")
    
    
    async def check_renewal_payment_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Verify renewal payment and proceed to referrer step if successful"""
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
    
        try:
            renewal_fee = context.user_data.get("renewal_fee")
            if not renewal_fee:
                await query.edit_message_text("❌ Missing payment data. Please restart.")
                return
    
            purpose = "renewal"
            tx_ref = None
    
            # Retrieve latest matching tx_ref
            async with get_async_db_connection() as db:
                async with db.execute("""
                    SELECT tx_ref FROM payment_transactions 
                    WHERE user_id = ? AND purpose = ? AND status = 'pending'
                    ORDER BY rowid DESC LIMIT 1
                """, (user_id, purpose)) as cursor:
                    row = await cursor.fetchone()
                    if row:
                        tx_ref = row[0]
    
            if not tx_ref:
                await query.edit_message_text("❌ No pending renewal payment found. Please try again.")
                return
    
            is_verified = await self.payment_processor.verify_payment(tx_ref)
    
            if not is_verified:
                await query.edit_message_text("❌ Payment not verified yet. Please wait and try again.")
                return
    
            # ✅ Mark payment as completed & update ETC fee
            async with get_async_db_connection() as db:
                async with db.execute("SELECT etc_fee FROM members WHERE user_id = ?", (user_id,)) as cursor:
                    row = await cursor.fetchone()
                    current_fee = row[0] if row and row[0] else 0
    
                new_total = current_fee + renewal_fee
    
                await db.execute("""
                    UPDATE payment_transactions 
                    SET status = 'completed', verified_at = ?, raw_response = ?
                    WHERE tx_ref = ?
                """, (datetime.now(), "verified", tx_ref))
    
                await db.execute("""
                    UPDATE members 
                    SET etc_fee = ?, last_payment_ref = ?, payment_method = 'flutterwave'
                    WHERE user_id = ?
                """, (new_total, tx_ref, user_id))
    
                await db.commit()
    
            # ➡️ Proceed to referrer step
            await self.show_referrer_renewal_payment(update, context)
    
        except Exception as e:
            logger.error(f"Renewal payment check error (user {user_id}): {e}", exc_info=True)
            await query.edit_message_text("❌ An error occurred during verification. Please try again.")
    
    async def show_referrer_renewal_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Prompt user to pay their referrer after MFB payment is confirmed"""
        query = update.callback_query
        await query.answer()
        
        referrer_amount = context.user_data.get('referrer_amount')
        referrer_username = context.user_data.get('referrer_username')
        
        buttons = [
            [InlineKeyboardButton(f"PAY REFERRER SHARE ({referrer_amount:,.2f} USDT)", 
                                callback_data="pay_referrer")]
        ]
        
        await query.edit_message_text(
            f"*Step 4 of 5 – Pay Referrer Now*\n\n"
            f"✅ *MFB Payment Successful!*\n\n"
            f"Now send your Referrer’s bonus directly to them:\n"
            f"• 💸 Amount: *{referrer_amount:,.2f} USDT*\n"
            f"• 👤 Referrer: @{referrer_username}\n\n"
            "👉 Once payment is done, click below to notify us:",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.MARKDOWN
        )
    
    async def pay_referrer(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle referrer payment confirmation flow"""
        query = update.callback_query
        await query.answer()
        user = query.from_user
        referrer_username = context.user_data.get('referrer_username')
        referrer_amount = context.user_data.get('referrer_amount')
    
        # Fetch referrer ID from DB
        async with get_async_db_connection() as db:
            async with db.execute(
                "SELECT user_id FROM members WHERE username = ?", 
                (referrer_username,)
            ) as cursor:
                row = await cursor.fetchone()
                referrer_id = row[0] if row else None
    
            # Record pending payment claim
            await db.execute("""
                INSERT INTO payment_confirmations 
                (user_id, username, referrer_id, amount, payment_type, status) 
                VALUES (?, ?, ?, ?, 'referrer', 'pending')
            """, (user.id, user.username, referrer_id, referrer_amount))
            await db.commit()
    
        # Notify user
        await query.edit_message_text(
            f"⏳ *Waiting for Referrer Confirmation*\n\n"
            f"We've notified @{referrer_username} about your payment of {referrer_amount:,.2f} USDT.\n"
            "This will update automatically once they confirm.",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("🔄 Refresh Status", callback_data="check_referrer_renewal_status")
            ]]),
            parse_mode=ParseMode.MARKDOWN
        )
    
        # Notify referrer
        try:
            await context.bot.send_message(
                chat_id=referrer_id,
                text=(
                    f"💰 *Payment Notification*\n\n"
                    f"@{user.username} claims to have paid you {referrer_amount:,.2f} USDT.\n"
                    f"Please verify and confirm:"
                ),
                reply_markup=InlineKeyboardMarkup([[
                    InlineKeyboardButton(
                        "✅ CONFIRM RECEIVED", 
                        callback_data=f"payment_confirm_referrer_{user.id}"
                    )],
                ]),
                parse_mode=ParseMode.MARKDOWN
            )
        except Exception as e:
            logger.error(f"Referrer notification failed: {e}")
    
    async def handle_referrer_renewal_confirmation(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Process referrer's confirmation response with complete DB updates"""
        query = update.callback_query
        await query.answer()
        
        try:
            _, action, _, user_id_str = query.data.split('_')
            user_id = int(user_id_str)
            referrer_id = query.from_user.id
            if not referrer_id:
                logger.warning(f"No referrer ID found during confirmation for user {user_id}")
            
            async with get_async_db_connection() as db:
                # 1. Update payment confirmation status
                status = 'confirmed' if action == 'confirm' else 'denied'
                await db.execute("""
                    UPDATE payment_confirmations 
                    SET status = ?, 
                        confirmed_at = datetime('now'),
                        confirmed_by = ?
                    WHERE user_id = ? 
                    AND payment_type = 'referrer'
                    AND referrer_id = ?
                """, (status, f"@{query.from_user.username}", user_id, referrer_id))
                
                # 2. Only proceed if confirmed
                if action == 'confirm':
                    # Get amounts from context (previously stored during ETC fee selection)
                    referrer_amount = context.user_data.get('referrer_amount', 0)
                    etc_fee = context.user_data.get('etc_fee', 0)
                    
                    # 3. Update member's referral relationship
                    await db.execute("""
                        UPDATE members
                        SET 
                            referrer_id = ?,
                            referrer_username = ?,
                            last_payment_date = datetime('now'),
                            expiry_date = date('now', '+1 year')
                        WHERE user_id = ?
                    """, (
                        referrer_id,
                        query.from_user.username,
                        user_id
                    ))
                    
                    # 4. Record transaction
                    await db.execute("""
                        INSERT INTO transactions
                        (user_id, amount, transaction_type, recipient_id, status)
                        VALUES (?, ?, 'referral_payment', ?, 'completed')
                    """, (user_id, referrer_amount, referrer_id))
                    
                    # 5. Update referrer's earnings
                    await db.execute("""
                        UPDATE members
                        SET 
                            total_earnings = COALESCE(total_earnings, 0) + ?,
                            last_payout_date = datetime('now')
                        WHERE user_id = ?
                    """, (referrer_amount, referrer_id))
                    
                await db.commit()
    
            # Notify referrer
            await query.edit_message_text("✅ Confirmation recorded. Thank you!")
    
            # Notify user and complete renewal
            if action == 'confirm':
                await context.bot.send_message(
                    chat_id=user_id,
                    text="✅ Referrer confirmed your payment! Finalizing renewal..."
                )
                await self.complete_renewal(user_id, context)
            else:
                await context.bot.send_message(
                    chat_id=user_id,
                    text="❌ Referrer couldn't verify your payment. Please contact support."
                )
    
        except Exception as e:
            logger.error(f"Referrer confirmation error: {e}")
            await query.answer("⚠️ Error processing confirmation", show_alert=True)
    
    async def check_referrer_renewal_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Check status of referrer payment confirmation"""
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
        
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT status FROM payment_confirmations 
                WHERE user_id = ? AND payment_type = 'referrer'
            """, (user_id,)) as cursor:
                row = await cursor.fetchone()
                status = row[0] if row else None
    
        if status == 'confirmed':
            await self.complete_renewal(user_id, context)
        elif status == 'denied':
            await query.edit_message_text(
                "❌ Payment not verified by referrer. Please contact support."
            )
        else:
            await query.answer("Still waiting for referrer confirmation...", show_alert=True)
    
    async def complete_renewal(self, user_id: int, context: ContextTypes.DEFAULT_TYPE):
        """Finalize the renewal process"""
        try:
            etc_fee = context.user_data.get("etc_fee", 0)
            referrer_amount = context.user_data.get("referrer_amount", 0)
            mfb_amount = context.user_data.get("mfb_amount", 0)
            referrer_username = context.user_data.get("referrer_username")
            new_fee = etc_fee  # Using etc_fee as the new_fee value

            async with get_async_db_connection() as db:
                # Get referrer ID
                async with db.execute("SELECT user_id FROM members WHERE username = ?", (referrer_username,)) as cursor:
                    row = await cursor.fetchone()
                    referrer_id = row[0] if row else None
    
                # Update member
                await db.execute("""
                    UPDATE members
                    SET last_payment_date = datetime('now'),
                        expiry_date = date('now', '+1 year'),
                        etc_fee = ?,
                        referrer_amount = ?,
                        mfb_amount = ?,
                        referrer_id = ?,
                        referrer_username = ?
                    WHERE user_id = ?
                """, (etc_fee, referrer_amount, mfb_amount, referrer_id, referrer_username, user_id))
    
                # Log transaction
                await db.execute("""
                    INSERT INTO transactions
                    (user_id, amount, transaction_type, recipient_id, status)
                    VALUES (?, ?, 'renewal', NULL, 'completed')
                """, (user_id, etc_fee))
    
                # Referrer payment transaction
                if referrer_id:
                    await db.execute("""
                        INSERT INTO transactions
                        (user_id, amount, transaction_type, recipient_id, status)
                        VALUES (?, ?, 'referral_payment', ?, 'completed')
                    """, (user_id, referrer_amount, referrer_id))
    
                    # Update referrer
                    await db.execute("""
                        UPDATE members
                        SET total_earnings = COALESCE(total_earnings, 0) + ?,
                            last_payout_date = datetime('now')
                        WHERE user_id = ?
                    """, (referrer_amount, referrer_id))
    
                await db.commit()
    
            success_msg = await context.bot.send_message(
                chat_id=user_id,
                text="Step 5 of 5 - ✅ Your renewal is successful and your membership has been extended! You can now access the private group.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔗 ACCESS PRIVATE GROUP", url=PRIVATE_GROUP_INVITE_LINK)]]),
            parse_mode="Markdown"
        )
        
            await self.referral_system.update_bonus(user_id, f"renewal_fee_{new_fee}")
        
            return success_msg

        except Exception as e:
            logger.error(f"[Renewal] Could not complete renewal: {e}", exc_info=True)
            await context.bot.send_message(
                chat_id=user_id,
                text="⚠️ Something went wrong while completing your renewal. Please contact support."
            )
            return None
                
    def register_renewal_handlers(self, app: Application):
        """Register all renewal-specific handlers"""
        handlers = [
            CommandHandler("renew", self.renew),
            CallbackQueryHandler(self.handle_renewal_payment, pattern="^etc_fee_"),
            CallbackQueryHandler(self.check_renewal_payment_status, pattern="^check_renewal_status$"),  # Renamed
            CallbackQueryHandler(self.show_referrer_renewal_payment, pattern="^pay_referrer_renewal$"),  # Renamed
            CallbackQueryHandler(self.check_referrer_renewal_status, pattern="^check_referrer_renewal_status$"),  # Renamed
            CallbackQueryHandler(self.handle_referrer_renewal_confirmation, pattern="^payment_confirm_referrer_renewal_")  # Renamed
        ]
        
        for handler in handlers:
            app.add_handler(handler)

            
