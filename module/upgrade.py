# module/upgrade.py
# Standard library
from datetime import datetime
import time

# Third-party
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

# Intra-project imports
from core.helpers import refresh_username
from telegram.ext import (
    CommandHandler,
    Application,
    CallbackQueryHandler,
    ContextTypes
)
from telegram.constants import ParseMode

# Intra-project
from core.config import GROUP_ID, ADMIN_IDS, PRIVATE_GROUP_INVITE_LINK, logger
from core.db_utils import get_async_db_connection
from core.constants import REFERRAL_TIERS
from module.referral import ReferralSystem
from module.payment import PaymentProcessor

class UpgradeFlow:
    def __init__(self, group_id: int, referral_system: ReferralSystem, payment_processor: PaymentProcessor):
        self.group_id = group_id
        self.referral_system: ReferralSystem = referral_system  # Explicit type hint
        self.payment_processor: PaymentProcessor = payment_processor

    async def upgrade(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Initializes upgrade context for a member"""
        user_id = update.effective_user.id
        await refresh_username(update.effective_user.id, update.effective_user.username)
    
        async with get_async_db_connection() as db:
            async with db.execute("SELECT status FROM members WHERE user_id = ?", (user_id,)) as cursor:
                row = await cursor.fetchone()
    
        if not row or row[0] != "active":
            await update.message.reply_text("❌ You must be an active member to request an upgrade.")
            return
    
        context.user_data['upgrade_mode'] = True
        referrer_username = context.user_data.get('referrer_username') or "your referrer"
        await update.message.reply_text(
            f"✅ Upgrade Mode Activated.\n\nTo begin, send /start_upgrade\n\n"
            f"Your referrer: {referrer_username}"
        )
    
        await update.message.reply_text(
            "🙋‍♂️ What would you like to upgrade?",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("📈 ETC Fee", callback_data="upgrade_type_etc_fee")],
                [InlineKeyboardButton("🎯 Referral Tier", callback_data="upgrade_type_tier")]
            ])
        )      
    
    async def handle_upgrade_type_selection(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
    
        data = query.data
        if data == "upgrade_type_etc_fee":
            await self.prompt_etc_fee(update, context)
        elif data == "upgrade_type_tier":
            await self.upgrade_tier(update, context)

    async def upgrade_tier(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handles tier upgrade using donation."""
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
    
        async with get_async_db_connection() as db:
            member = await db_fetchone("""
                SELECT real_referrals, simulated_referrals, referral_tier, is_certified
                FROM members WHERE user_id = ?
            """, (user_id,))
    
            if not member:
                await query.edit_message_text("❌ You are not a registered member.")
                return
    
            if not member["is_certified"]:
                await query.edit_message_text("❌ Only certified members can upgrade their tier.")
                return

# Prevent quick successive upgrades (7-day cooldown)
            last_upgrade = member.get("last_tier_upgrade") or 0
            now = int(time.time())
            days_since_upgrade = (now - last_upgrade) // 86400

            if last_upgrade and days_since_upgrade < 7:
                remaining = 7 - days_since_upgrade
                await query.edit_message_text(
                    f"⏳ Please wait *{remaining} more day(s)* before upgrading again.\n"
                    "You can only simulate a tier upgrade once every 7 days.",
                    parse_mode=ParseMode.MARKDOWN
                )
                return
    
            real = member["real_referrals"] or 0
            simulated = member["simulated_referrals"] or 0
            total_referrals = real + simulated
            current_tier = member["referral_tier"] or 0
    
            # Get sorted tiers
            tier_thresholds = sorted(REFERRAL_TIERS.keys())
            next_tier = None
            required = None
            tier_label = None
    
            for threshold in tier_thresholds:
                if total_referrals < threshold:
                    required = threshold
                    next_tier = tier_thresholds.index(threshold) + 1
                    tier_label = REFERRAL_TIERS[threshold]
                    break
    
            if not next_tier:
                await query.edit_message_text("🎉 You’re already on the highest tier! Nothing more to upgrade.")
                return
    
            deficit = required - total_referrals
    
            if deficit <= 0:
                await query.edit_message_text(
                    "🎯 You already meet the referral count for the next tier.\n"
                    "No donation is required. Wait for automatic upgrade or contact support."
                )
                return
    
            usdt_required = deficit * 10
            context.user_data.update({
                "tier_upgrade_deficit": deficit,
                "tier_upgrade_usdt": usdt_required,
                "next_tier": next_tier,
                "tier_label": tier_label
            })
    
            await query.edit_message_text(
                f"*🔼 Tier Upgrade to: {tier_label}*\n\n"
                f"• Real Referrals: {real}\n"
                f"• Simulated Referrals: {simulated}\n"
                f"• Total Referrals: {total_referrals}\n"
                f"• Referrals Required: {required}\n"
                f"• Simulated Needed: {deficit}\n"
                f"• Donation Required: {usdt_required} USDT\n\n"
                "Proceed to pay this amount to be upgraded immediately.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("💳 Pay Now", callback_data="pay_tier_upgrade")],
                    [InlineKeyboardButton("❌ Cancel", callback_data="cancel_tier_upgrade")]
                ]),
                parse_mode=ParseMode.MARKDOWN
            )

    async def handle_tier_upgrade_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handles payment generation for tier upgrade."""
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
    
        try:
            usdt_required = context.user_data.get("tier_upgrade_usdt")
            if not usdt_required:
                await query.edit_message_text("❌ Upgrade amount not found. Please restart the process.")
                return
    
            payment_link = await self.payment_processor.generate_payment_link(
                user_id=user_id,
                amount=usdt_required,
                purpose="tier_upgrade",
                context=context
            )
    
            if not payment_link:
                await query.edit_message_text("❌ Failed to generate payment link. Please try again.")
                return
    
            await query.edit_message_text(
                f"💳 *Tier Upgrade Payment*\n\n"
                f"Amount: {usdt_required} USDT\n\n"
                "Click below to pay and confirm your upgrade.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("💳 Pay Now", url=payment_link)],
                    [InlineKeyboardButton("✅ I've Paid", callback_data="confirm_tier_upgrade")]
                ]),
                parse_mode=ParseMode.MARKDOWN
            )
    
        except Exception as e:
            logger.error(f"[handle_tier_upgrade_payment] Error for user {user_id}: {e}", exc_info=True)
            await query.edit_message_text("❌ An unexpected error occurred.")

    async def verify_tier_upgrade_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
        usdt_required = context.user_data.get("tier_upgrade_usdt")
        deficit = context.user_data.get("tier_upgrade_deficit")
        next_tier = context.user_data.get("next_tier")
    
        tx_ref = None
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT tx_ref FROM payment_transactions
                WHERE user_id = ? AND purpose = 'tier_upgrade' AND status = 'pending'
                ORDER BY rowid DESC LIMIT 1
            """, (user_id,)) as cursor:
                row = await cursor.fetchone()
                if row:
                    tx_ref = row["tx_ref"]
    
        if not tx_ref:
            await query.edit_message_text("❌ No payment found for this upgrade.")
            return
    
        verified = await self.payment_processor.verify_payment(tx_ref)
    
        if not verified:
            await query.edit_message_text("❌ Payment not yet verified. Please wait a moment and try again.")
            return
    
        # Mark payment as complete
        async with get_async_db_connection() as db:
            await db.execute("""
                UPDATE upgrade_submissions 
                SET status = 'completed', verified_at = ?, raw_response = ?
                WHERE tx_ref = ?
            """, (datetime.now(), "verified", tx_ref))
    
            await db.execute("""
    UPDATE members
    SET simulated_referrals = simulated_referrals + ?, last_tier_upgrade_at = ?
    WHERE user_id = ?
""", (deficit, datetime.now().isoformat(), user_id))

            await db.commit()

        # ✅ Auto-upgrade tier via referral handler
        await self.referral_system.update_bonus(user_id, f"upgrade_tier_{usdt_required}")
    
        await query.edit_message_text(
            f"🎉 Tier upgrade successful!\n{deficit} referrals simulated and your tier has been updated.",
            parse_mode=ParseMode.MARKDOWN
        )

    async def start_upgrade(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Trigger ETC fee selection as part of upgrade"""
        if not context.user_data.get("upgrade_mode"):
            await update.message.reply_text("⚠️ Please send /upgrade first to begin.")
            return
    
        await self.prompt_etc_fee(update, context)
    
    async def prompt_etc_fee(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Prompt user to select their ETC Fee amount via inline buttons."""
        text = (
            "*Step 1 of 4 – 💼 Upgrade Your ETC Fee (Entrance, Training & Certification)*\n\n"
            "• 🚀 This *upgrade* increases your Referral Percent bonus and increases your limits.\n"
            "*💡 You can pay the full 100 USDT or increase it gradually, but it must be higher than your current ETC Fee.* "
            "Higher payments unlock higher limits and bonuses.\n\n"
            "👇 *Select your ETC Fee amount below:*"
        )

        logger.info(f"Prompted ETC Fee for user {update.effective_user.id}")
        context.user_data['awaiting_etc_fee'] = True

        # Define ETC Fee options
        fee_options = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        buttons = [[InlineKeyboardButton(f"{fee} USDT", callback_data=f"etc_fee_{fee}")] for fee in fee_options]
        markup = InlineKeyboardMarkup(buttons)

        if update.callback_query:
            await update.callback_query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
        elif update.message:
            await update.message.reply_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)

        logger.info(f"ETC Fee prompt triggered by user {update.effective_user.id}")
    
    async def handle_upgrade_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle upgrade fee selection and initiate payment"""
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
    
        try:
            amount = context.user_data.get("upgrade_fee")
            if not amount:
                await query.edit_message_text("❌ Upgrade fee not found. Please restart the process.")
                return
    
            # Optionally: fetch referral percent again or use a fixed value for upgrades
            referral_percent = 20  # Or pull from dashboard_settings if needed
            referrer_amount = amount * (referral_percent / 100)
            mfb_amount = amount - referrer_amount
    
            context.user_data['referrer_amount'] = referrer_amount
            context.user_data['mfb_amount'] = mfb_amount
    
            payment_link = await self.payment_processor.generate_payment_link(
                user_id=user_id,
                amount=mfb_amount,
                purpose="upgrade",
                context=context
            )
    
            if not payment_link:
                await query.edit_message_text("❌ Failed to generate payment link. Please try again.")
                return
    
            message = (
                f"*🔄 Upgrade Payment Step*\n\n"
                f"🧾 *Upgrade Fee:* {amount:,} USDT\n"
                f"🔹 *MFB Share ({100 - referral_percent}%):* {mfb_amount:,.2f} USDT\n"
                f"🔸 *Referrer Bonus ({referral_percent}%):* {referrer_amount:,.2f} USDT\n\n"
                "👉 You’ll now pay only the *MFB share*. Referrer bonus will be handled after this step."
            )
    
            buttons = [
                [InlineKeyboardButton("💳 Pay Now", url=payment_link)],
                [InlineKeyboardButton("✅ I've Paid", callback_data="check_upgrade_payment")]
            ]
    
            await query.edit_message_text(
                text=message,
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.MARKDOWN
            )
    
        except Exception as e:
            logger.error(f"Upgrade fee handling error for user {user_id}: {e}", exc_info=True)
            await query.edit_message_text("❌ An error occurred during upgrade fee setup.")
    
    
    async def check_upgrade_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Verify upgrade payment and proceed"""
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
    
        try:
            mfb_amount = context.user_data.get("mfb_amount")
            if not mfb_amount:
                await query.edit_message_text("❌ Missing upgrade payment data. Please restart.")
                return
    
            purpose = "upgrade"
            tx_ref = None
    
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
                await query.edit_message_text("❌ No recent pending upgrade payment found.")
                return
    
            is_verified = await self.payment_processor.verify_payment(tx_ref)
    
            if not is_verified:
                await query.edit_message_text("❌ Payment not verified yet. Please try again shortly.")
                return
    
            # ✅ Mark as complete
            async with get_async_db_connection() as db:
                await db.execute("""
                    UPDATE payment_transactions 
                    SET status = 'completed', verified_at = ?, raw_response = ?
                    WHERE tx_ref = ?
                """, (datetime.now(), "verified", tx_ref))
    
                await db.execute("""
                    UPDATE members SET 
                        last_payment_ref = ?, 
                        payment_method = 'flutterwave'
                    WHERE user_id = ?
                """, (tx_ref, user_id))
    
                await db.commit()
    
            # Proceed with upgrade logic
            await self.show_referrer_upgrade_payment(update, context)
    
        except Exception as e:
            logger.error(f"Upgrade payment verification error for {user_id}: {e}", exc_info=True)
            await query.edit_message_text("❌ Error verifying upgrade payment. Try again later.")

    async def show_referrer_upgrade_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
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
            f"*Step 7 of 8 – Pay Referrer Now*\n\n"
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
                InlineKeyboardButton("🔄 Refresh Status", callback_data="check_referrer_upgrade_status")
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
    
    async def handle_referrer_confirmation(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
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
    
            # Notify user and complete upgrade
            if action == 'confirm':
                await context.bot.send_message(
                    chat_id=user_id,
                    text="✅ Referrer confirmed your payment! Finalizing upgrade..."
                )
                await self.complete_upgrade(user_id, context)
            else:
                await context.bot.send_message(
                    chat_id=user_id,
                    text="❌ Referrer couldn't verify your payment. Please contact support."
                )
    
        except Exception as e:
            logger.error(f"Referrer confirmation error: {e}")
            await query.answer("⚠️ Error processing confirmation", show_alert=True)
    
    async def check_referrer_upgrade_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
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
            await self.complete_upgrade(user_id, context)
        elif status == 'denied':
            await query.edit_message_text(
                "❌ Payment not verified by referrer. Please contact support."
            )
        else:
            await query.answer("Still waiting for referrer confirmation...", show_alert=True)
    
    async def complete_upgrade(self, user_id: int, context: ContextTypes.DEFAULT_TYPE):
        """Finalize the upgrade and extend membership"""
        try:
            async with get_async_db_connection() as db:
                referrer_amount = context.user_data.get('referrer_amount', 0)
                mfb_amount = context.user_data.get('mfb_amount', 0)
                etc_fee = context.user_data.get('etc_fee', 0)
                new_fee = etc_fee  # Using etc_fee as the new_fee value
    
                await db.execute("""
                    UPDATE members
                    SET last_payment_date = datetime('now'),
                        expiry_date = date('now', '+1 year'),
                        etc_fee = ?,
                        referrer_amount = ?,
                        mfb_amount = ?
                    WHERE user_id = ?
                """, (etc_fee, referrer_amount, mfb_amount, user_id))
                await db.commit()
    
            await context.bot.send_message(
                chat_id=user_id,
                text="✅ Your upgrade is successful and your ETC Fee has been increased! You can now access the private group.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔗 ACCESS PRIVATE GROUP", url=PRIVATE_GROUP_INVITE_LINK)]]),
                parse_mode="Markdown"
            )
        
            await self.referral_system.update_bonus(user_id, f"upgrade_fee_{new_fee}")
    
            # Fetch user's chat info once
            chat = await context.bot.get_chat(user_id)
            username = chat.username or user_id  # fallback in case username is None
            
            for admin_id in ADMIN_IDS:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=f"🔄 Member @{username} just completed an upgrade.",
                    parse_mode=ParseMode.MARKDOWN
                )
    
        except Exception as e:
            logger.error(f"[Upgrade] Could not complete upgrade: {e}", exc_info=True)
            await context.bot.send_message(
                chat_id=user_id,
                text="⚠️ Something went wrong while completing your upgrade. Please contact support."
            )

    def register_upgrade_handlers(self, app: Application) -> None:
        """Register all upgrade-related handlers with the application."""
        upgrade_flow = UpgradeFlow(
            group_id=GROUP_ID,  # Make sure GROUP_ID is defined in config
            referral_system=self.referral_system,
            payment_processor=self.payment_processor
        )
        
        # Command handlers
        app.add_handler(CommandHandler("upgrade", upgrade_flow.upgrade))
        app.add_handler(CommandHandler("start_upgrade", upgrade_flow.start_upgrade))
        
        # Callback handlers
        app.add_handler(CallbackQueryHandler(upgrade_flow.handle_upgrade_payment, pattern="^etc_fee_"))
        app.add_handler(CallbackQueryHandler(upgrade_flow.check_upgrade_payment, pattern="^check_upgrade_payment$"))
        app.add_handler(CallbackQueryHandler(upgrade_flow.show_referrer_upgrade_payment, pattern="^pay_referrer$"))
        app.add_handler(CallbackQueryHandler(upgrade_flow.check_referrer_upgrade_status, pattern="^check_referrer_upgrade_status$"))
        app.add_handler(CallbackQueryHandler(upgrade_flow.handle_referrer_confirmation, pattern="^payment_confirm_referrer_"))
        app.add_handler(CallbackQueryHandler(self.handle_tier_upgrade_payment, pattern="^pay_tier_upgrade$"))
        app.add_handler(CallbackQueryHandler(self.verify_tier_upgrade_payment, pattern="^verify_tier_upgrade_payment$"))

