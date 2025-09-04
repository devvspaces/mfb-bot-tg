# module/subscription.py
# Standard library
import re
from datetime import datetime, timedelta, timezone
from html import escape

# Third-party
from telegram.constants import ParseMode
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ChatJoinRequest,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ChatMemberHandler,
    ChatJoinRequestHandler,
    ContextTypes,
    filters
)

# Intra-project
from core.config import ADMIN_IDS, PRIVATE_GROUP_INVITE_LINK, logger
from core.db_utils import get_async_db_connection, sanitize_user_input, db_fetchone, get_system_owner_username
from core.helpers import refresh_username
from module.payment import PaymentProcessor
from module.referral import ReferralSystem
from module.metrics import MetricsTracker
from module.recognition import PublicRecognition

class Subscription:
    def __init__(
        self, 
        referral_system: ReferralSystem,
        payment_processor: PaymentProcessor,
        metrics: MetricsTracker,
        recognition: PublicRecognition,
        group_id: int
    ):
        """
        Initialize subscription management system
        
        Args:
            referral_system: Handles referral logic and bonuses
            payment_processor: Processes payments
            metrics: Tracks system metrics
            recognition: Handles public recognition features
            group_id: ID of the private group for access control
        """
        self.group_id = group_id  # Now properly initialized
        self.payment_processor = payment_processor
        self.referral_system = referral_system
        self.metrics = metrics
        self.recognition = recognition

        
    async def _is_bot_admin(self, user_id: int) -> bool:
        """Check if user is a bot admin with HTML formatted response"""
        is_admin = user_id in ADMIN_IDS
        logger.info(
            f"Admin check for user {user_id}: {'✅' if is_admin else '❌'}"
        )
        return is_admin
    
    async def reply_to_user(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle admin replies to users with HTML formatting"""
        if not update.message.reply_to_message:
            logger.warning(
                "<b>Invalid reply attempt</b> - Message not a reply",
                extra={'user_id': update.effective_user.id}
            )
            return

        try:
            # Extract original message info
            original_msg = update.message.reply_to_message.text or ""
            match = re.search(r"user_(\d+)", original_msg)
            if not match:
                await update.message.reply_text(
                    "⚠️ *Invalid message format*\n"
                    "I can only reply to properly formatted user messages.",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

            recipient_id = int(match.group(1))
            admin_mention = (
                f"<a href='tg://user?id={update.effective_user.id}'>"
                f"Admin {update.effective_user.username or update.effective_user.id}"
                f"</a>"
            )

            # Forward the reply
            await context.bot.send_message(
                chat_id=recipient_id,
                text=(
                    "📬 *Message from Support*\n\n"
                    f"{update.message.text}\n\n"
                    f"_Reply sent by [{update.effective_user.username or update.effective_user.id}](tg://user?id={update.effective_user.id})_"
                ),
                parse_mode=ParseMode.MARKDOWN
            )

            # Confirm to admin
            await update.message.reply_text(
                f"✅ *Reply sent to user `{escape(match.group(1))}`*",
                parse_mode=ParseMode.MARKDOWN
            )

        except Exception as e:
            logger.error(
                f"<b>Error forwarding reply:</b> {escape(str(e))}",
                exc_info=True
            )
            await update.message.reply_text(
                "❌ *Failed to send reply*\n"
                "The user may have blocked the bot or left the chat.",
                parse_mode=ParseMode.MARKDOWN
            )
    
    async def add_me(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """ONLY for initial database setup - adds the very first system owner"""
        user = update.effective_user
        username = user.username or "NoUsername"
        clean_username = await sanitize_user_input(username)
        now = datetime.now(timezone.utc)
        expiry_date = (now + timedelta(days=365 * 10)).strftime("%Y-%m-%d")
    
        try:
            async with get_async_db_connection() as db:
                # Check if any members already exist
                async with db.execute("SELECT COUNT(*) FROM members") as cursor:
                    member_count = (await cursor.fetchone())[0]
    
                # Log the command usage
                await db.execute("""
                    INSERT INTO user_interactions (user_id, command_used)
                    VALUES (?, ?)
                """, (user.id, "add_me"))
    
                if member_count > 0:
                    await db.commit()
                    await update.message.reply_text(
                        "❌ *Command Restricted*\n"
                        "This command is only for initial setup when the database is empty.",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    return
    
                # Must be verified bot admin
                if not await self._is_bot_admin(user.id):
                    await db.commit()
                    await update.message.reply_text(
                        "❌ *Permission Denied*\n"
                        "Only the system owner can initialize the database.",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    return
                
                await db.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?)",
                    ("system_owner_username", clean_username)
                )
                    
                await db.execute("""
                    INSERT INTO members (
                        user_id, username, status, etc_fee, mfb_amount, referrer_amount,
                        last_payment_ref, payment_method, join_date, expiry_date,
                        invite_link, link_expiry_date, timezone, country,
                        referrer_id, referrer_username, is_certified, referral_tier,
                        total_referrals, real_referrals, simulated_referrals,
                        referrals_circle_builder, referrals_bridge_builder,
                        referrals_clan_creator, referrals_tribe_master, referrals_backbone_legend,
                        requested_referrer_change, referral_percent, is_paused, pending_request,
                        accepted_tos, accepted_privacy, acceptance_date,
                        is_admin, is_group_admin, last_active
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    user.id,
                    clean_username,
                    'active',       # status
                    0,              # etc_fee
                    0,              # mfb_amount
                    0,              # referrer_amount
                    None,           # last_payment_ref
                    None,           # payment_method
                    now.strftime("%Y-%m-%d"),
                    expiry_date,
                    None,           # invite_link
                    None,           # link_expiry_date
                    None,           # timezone
                    "ALL",          # country
                    -1,             # referrer_id
                    clean_username, # self-referrer
                    True,           # is_certified
                    "System Owner 👑",  # referral_tier
                    0,  # total_referrals
                    0,  # real_referrals
                    0,  # simulated_referrals
                    0,  # referrals_circle_builder
                    0,  # referrals_bridge_builder
                    0,  # referrals_clan_creator
                    0,  # referrals_tribe_master
                    0,  # referrals_backbone_legend
                    False,  # requested_referrer_change
                    0,      # referral_percent
                    False,  # is_paused
                    0,      # pending_request
                    True,   # accepted_tos
                    True,   # accepted_privacy
                    now.strftime("%Y-%m-%d"),  # acceptance_date
                    1,      # is_admin
                    0,      # is_group_admin
                    now.strftime("%Y-%m-%d %H:%M:%S")  # last_active
                ))
    
                await db.commit()
    
            await update.message.reply_text(
                f"✅ *System Initialized!*\n\n"
                f"@{clean_username} added as the first certified admin (System Owner).\n\n"
                "You may now begin inviting up to 5 co-founders. All other members must join via referral.",
                parse_mode=ParseMode.MARKDOWN
            )
            logger.info(f"System initialized by @{clean_username} (ID: {user.id})")
    
        except Exception as e:
            logger.error(f"Error during system initialization by @{clean_username}: {str(e)}")
            await update.message.reply_text(
                "❌ *System Initialization Failed*\n"
                "Please check logs or contact support.",
                parse_mode=ParseMode.MARKDOWN
            )

    # --- Subscription Flow Start ---

    async def subscribe(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handles new user subscription only (not renewals)."""
        user = update.effective_user
        user_id = user.id
        username = user.username or ""
        await refresh_username(user.id, user.username)
    
        async with get_async_db_connection() as db:
            # ✅ Ensure member record exists for referrer tracking
            await db.execute("""
                INSERT OR IGNORE INTO members (user_id, username)
                VALUES (?, ?)
            """, (user_id, username))
            await db.commit()
    
            # ✅ Check for existing subscription
            member = await db_fetchone("""
                SELECT expiry_date FROM members WHERE user_id = ?
            """, (user_id,))
    
            if member and member["expiry_date"]:
                expiry_date = datetime.strptime(member["expiry_date"], "%Y-%m-%d").replace(tzinfo=timezone.utc)
                days_remaining = (expiry_date - datetime.now(timezone.utc)).days
    
                if days_remaining > 0:
                    await update.message.reply_text(
                        "⚠️ You already have an active or expired subscription.\n"
                        "Use /renew to continue your membership."
                    )
                    return
    
        # New subscription flow
        context.user_data['is_renewal'] = False
        await self._start_onboarding(update, context)
    
    async def _start_onboarding(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        context.user_data['tos_acceptance'] = {
            'legal_age': False,
            'terms_of_service': False,
            'privacy_policy': False
        }
    
        buttons = [
            [
                InlineKeyboardButton("◻ I am of legal age", callback_data="legal_age"),
                InlineKeyboardButton("◻ I accept Terms of Service", callback_data="terms_of_service"),
                InlineKeyboardButton("◻ I accept Privacy Policy", callback_data="privacy_policy")
            ],
            [InlineKeyboardButton("I AGREE AND ACCEPT", callback_data="requirements_not_met")]
        ]
    
        text = (
            "*Step 1 of 8 – Terms & Privacy*\n\n"
            "👋 *Welcome to My Financial Backbone (MFB)!*\n\n"
            "Before we continue with your onboarding which would take less than 5 minutes, please:\n\n"
            "◻️ Confirm you're of *legal age* in your country\n"
            "📄 Read and accept our [Terms of Service](https://docs.google.com/document/d/1OzU8aY6JkSBMq9y10ivZURpsQ95kKnG85p7QS-zo7Pc/edit?usp=drive_link)\n"
            "🔐 Read and accept our [Privacy Policy](https://docs.google.com/document/d/18I_kp86K_BtGk5L56K6cppSsrsD7YHxbyk8_YpySjtw/edit?usp=drive_link)\n\n"
            "✅ *You must check all boxes to proceed to the next step*"
        )
    
        if update.message:
            await update.message.reply_text(
                text,
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.MARKDOWN,
                disable_web_page_preview=True
            )
        elif update.callback_query:
            await update.callback_query.edit_message_text(
                text,
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.MARKDOWN,
                disable_web_page_preview=True
            )
    
        async with get_async_db_connection() as db:
            await db.execute("""
                INSERT INTO user_interactions (user_id, command_used)
                VALUES (?, ?)
            """, (update.effective_user.id, "subscribe"))
            await db.commit()
    
    async def tos_button_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        
        if 'tos_acceptance' not in context.user_data:
            context.user_data['tos_acceptance'] = {
                'legal_age': False,
                'terms_of_service': False,
                'privacy_policy': False
            }
    
        if query.data in ['legal_age', 'terms_of_service', 'privacy_policy']:
            context.user_data['tos_acceptance'][query.data] = not context.user_data['tos_acceptance'][query.data]
            
            buttons = [[
                InlineKeyboardButton(
                    "✅ Legal age confirmed" if context.user_data['tos_acceptance']['legal_age'] else "◻ I am of legal age",
                    callback_data="legal_age"
                ),
                InlineKeyboardButton(
                    "✅ Terms accepted" if context.user_data['tos_acceptance']['terms_of_service'] else "◻ I accept Terms",
                    callback_data="terms_of_service"
                ),
                InlineKeyboardButton(
                    "✅ Privacy accepted" if context.user_data['tos_acceptance']['privacy_policy'] else "◻ I accept Privacy",
                    callback_data="privacy_policy"
                )
            ]]
    
            all_accepted = all(context.user_data['tos_acceptance'].values())
            buttons.append([InlineKeyboardButton(
                "✅ I AGREE AND ACCEPT" if all_accepted else "I AGREE AND ACCEPT",
                callback_data="accept_tos" if all_accepted else "requirements_not_met"
            )])
    
            await query.edit_message_text(
                text=query.message.text,
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.MARKDOWN,
                disable_web_page_preview=True
            )
    
        elif query.data == "accept_tos":
            if all(context.user_data['tos_acceptance'].values()):
                async with get_async_db_connection() as db:
                    await db.execute("""
                        UPDATE members SET
                            accepted_tos = TRUE,
                            accepted_privacy = TRUE,
                            acceptance_date = datetime('now'),
                            last_active = datetime('now')
                        WHERE user_id = ?
                    """, (query.from_user.id,))
                    await db.commit()
    
                # ✅ Skip username step if already set
                if query.from_user.username:
                    await self.prompt_referrer(update, context)
                else:
                    await self.prompt_username(update, context)
            else:
                await query.answer("Please accept all agreements first", show_alert=True)
    
        elif query.data == "requirements_not_met":
            await query.answer("You must check all boxes to proceed", show_alert=True)
    
    async def prompt_username(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        buttons = [[InlineKeyboardButton("✅ Username Activated", callback_data="username_activated")]]
        await update.callback_query.edit_message_text(
            "*Step 2 of 8: Set Your Telegram Username*\n\n"
            "✅ You're doing great!\n"
            "To participate in the MFB community, you need a Telegram username.\n\n"
            "If you don't have one yet:\n"
            "1. Go to *Settings*\n"
            "2. Tap *Edit Profile*\n"
            "3. Set a *Username* (e.g. @yourname)\n\n"
            "Once you're done, tap the button below 👇",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.MARKDOWN
        )
    
    async def check_username(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        user = query.from_user
    
        if user.username:
            await self.prompt_referrer(update, context)
        else:
            await query.edit_message_text(
                "❗ *Username Required*\n\n"
                "You must set a Telegram username to continue.\n"
                "Go to *Settings → Edit Profile* to create one.",
                parse_mode=ParseMode.MARKDOWN
            )
    
    async def prompt_referrer(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        # ✅ Skip prompt if referral already exists from context
        if context.user_data.get("referrer_username"):
            await self.prompt_etc_fee(update, context)
            return
    
        text = (
            "*Step 3 of 8 – Referrer Verification*\n\n"
            "Please enter the *Telegram Username* of the person who invited you (without the @ symbol).\n\n"
            "✅ Your referrer must be a certified member.\n"
            "❌ If invalid or ineligible, you'll need to enter another one."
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
                # ❌ Do not overwrite existing referrer
                existing_referrer = await db_fetchone(
                    "SELECT referrer_username FROM members WHERE user_id = ? AND referrer_username IS NOT NULL",
                    (user.id,)
                )
                if existing_referrer:
                    await update.message.reply_text(
                        "ℹ️ Your referrer has already been recorded and cannot be changed.",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    return

                # ✅ Validate referrer
                ref_row = await db_fetchone("""
                    SELECT user_id, username FROM members 
                    WHERE username = ? AND is_certified = 1
                """, (referrer,))
                
                if not ref_row or len(ref_row) < 2:
                    logger.warning(f"User {user.id} entered invalid or uncertified referrer: {referrer}")
                    await update.message.reply_text(
                        "❌ *Invalid Referrer*\n\n"
                        "Please ensure:\n"
                        "1. Username is correct\n"
                        "2. Member is certified\n"
                        "3. They're in our system",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    return

                referrer_id = ref_row["user_id"]
                actual_referrer_username = ref_row["username"]

                # ✅ Check if this user was actually invited by the referrer
                invited = await db_fetchone("""
                    SELECT 1 FROM invites 
                    WHERE referrer_id = ? AND invitee_username = ?
                """, (referrer_id, user.username.lower() if user.username else ""))
                
                if not invited:
                    await update.message.reply_text(
                        f"🚫 *Not Invited by @{referrer}*\n\n"
                        f"According to our records, you were not invited by @{referrer}.\n"
                        "Please ask them to add you to their invites list then try again.",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    return

                # ✅ Check if the referrer is the system owner
                system_owner_username = await get_system_owner_username()  # Remove self.
                is_system_owner = (
                    system_owner_username is not None 
                    and referrer == system_owner_username.lower()
                )

                if is_system_owner:
                    # Count how many referrals already exist for the system owner
                    count_row = await db_fetchone("""
                        SELECT COUNT(*) FROM members 
                        WHERE referrer_username = ?
                    """, (system_owner_username,))
                    
                    if count_row and count_row["COUNT(*)"] >= 5:
                        await update.message.reply_text(
                            "🚫 *System Owner Invite Limit Reached*\n\n"
                            "This special referral link has reached its maximum of 5 co-founders.\n"
                            "Please ask your inviter to give you a valid member's username.",
                            parse_mode=ParseMode.MARKDOWN
                        )
                        return

                    # ✅ Mark that no referral bonus should apply
                    context.user_data['referrer_username'] = system_owner_username
                    context.user_data['no_referral_bonus'] = True
                    context.user_data['awaiting_referrer'] = False

                    await self.prompt_country(update, context)
                    return

                # ✅ For normal referrers – check their uncertified referrals
                count_row = await db_fetchone("""
                    SELECT COUNT(*) FROM members 
                    WHERE referrer_id = ? AND is_certified = 0
                """, (referrer_id,))
                if count_row and count_row["COUNT(*)"] >= 5:
                    await update.message.reply_text(
                        "⚠️ *Referrer Limit Reached*\n\n"
                        f"@{referrer} already has 5 uncertified referrals.\n"
                        "They need to help them complete certification before referring new members.",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    return

                # ✅ Save for normal bonus flow
                context.user_data['referrer_username'] = referrer
                context.user_data['awaiting_referrer'] = False

                await self.prompt_country(update, context)

        except Exception as e:
            logger.error(f"Error validating referrer: {str(e)}", exc_info=True)
            await update.message.reply_text(
                "❌ *Verification Error*\nPlease try again later.",
                parse_mode=ParseMode.MARKDOWN
            )

    async def prompt_country(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        context.user_data['awaiting_country'] = True
    
        countries = [
            "🇳🇬 Nigeria", "🇰🇪 Kenya", "🇿🇦 South Africa", 
            "🇬🇭 Ghana", "🇺🇬 Uganda", "🇹🇿 Tanzania",
            "🇷🇼 Rwanda", "🇪🇬 Egypt", "🇲🇦 Morocco"
        ]
    
        keyboard = [[InlineKeyboardButton(country, callback_data=f"country:{country}")] for country in countries]
    
        message = (
            "*Step 4 of 8 – 🌍 Select Your Country*\n\n"
            "This helps us set your correct *timezone* for schedules, support, and communications.\n\n"
            "Please tap your country below to continue:"
        )        
        if update.callback_query:
            await update.callback_query.edit_message_text(
                message,
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode=ParseMode.MARKDOWN
            )
        else:
            await update.message.reply_text(
                message,
                reply_markup=InlineKeyboardMarkup(keyboard),
                parse_mode=ParseMode.MARKDOWN
            )

    async def handle_country_selection(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
    
        if not query.data.startswith("country:"):
            return
    
        country_label = query.data.split(":", 1)[1]
        country_timezone_map = {
            "🇳🇬 Nigeria": "Africa/Lagos",
            "🇰🇪 Kenya": "Africa/Nairobi",
            "🇿🇦 South Africa": "Africa/Johannesburg",
            "🇬🇭 Ghana": "Africa/Accra",
            "🇺🇬 Uganda": "Africa/Kampala",
            "🇹🇿 Tanzania": "Africa/Dar_es_Salaam",
            "🇷🇼 Rwanda": "Africa/Kigali",
            "🇪🇬 Egypt": "Africa/Cairo",
            "🇲🇦 Morocco": "Africa/Casablanca"
        }
    
        timezone = country_timezone_map.get(country_label)
    
        if timezone:
            # ✅ Save only to context, NOT the database
            context.user_data['country'] = country_label
            context.user_data['timezone'] = timezone
            context.user_data['awaiting_country'] = False
    
            await query.edit_message_text(
                f"✅ Country set to *{country_label}*\nYour timezone: `{timezone}`",
                parse_mode=ParseMode.MARKDOWN
            )
    
            await self.prompt_etc_fee(update, context)
        else:
            await query.edit_message_text("⚠️ Invalid country selection.")

    async def prompt_etc_fee(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Prompt user to select their ETC Fee amount via inline buttons."""
        text = (
            "*Step 5 of 8 – 💼 Pay Your ETC Fee (Entrance, Training & Certification)*\n\n"
            "This *once-a-year* fee grants you access to everything:\n"
            "• 📘 MFB Private Community\n"
            "• 🧪 Certification Test\n"
            "• 💼 Financial + Referral Dashboard\n"
            "• 🚀 Lifetime Business & Finance Resources\n\n"
            "🔒 *Referral link unlocks after certification.*\n\n"
            "*💡 You can pay the full 100 USDT or start with what you can (5 USDT minimum).* "
            "Higher payments unlock higher limits and bonuses.\n\n"
            "👇 *Select your ETC Fee amount below:*"
        )

        logger.info(f"Prompted ETC Fee for user {update.effective_user.id}")
        context.user_data['awaiting_etc_fee'] = True

        # Define ETC Fee options
        fee_options = [5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        buttons = [[InlineKeyboardButton(f"{fee} USDT", callback_data=f"etc_fee_{fee}")] for fee in fee_options]
        markup = InlineKeyboardMarkup(buttons)

        if update.callback_query:
            await update.callback_query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
        elif update.message:
            await update.message.reply_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)

        logger.info(f"ETC Fee prompt triggered by user {update.effective_user.id}")

    async def handle_subscription_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle ETC Fee selected via inline button and prompt for payment link."""
        query = update.callback_query
        await query.answer()
    
        user_id = update.effective_user.id
    
        if not context.user_data.get("awaiting_etc_fee"):
            logger.warning(f"Ignored ETC fee selection because awaiting_etc_fee is False for {user_id}")
            return
    
        try:
            fee_str = query.data.split("_")[-1]
            amount = int(fee_str)
    
            context.user_data['etc_fee'] = amount
            context.user_data['awaiting_etc_fee'] = False
    
            logger.info(f"ETC Fee selected by user {user_id}: {amount} USDT")
    
            # Get referral percentage
            async with get_async_db_connection() as db:
                async with db.execute(
                    "SELECT referral_bonus_percent FROM dashboard_settings LIMIT 1"
                ) as cursor:
                    row = await cursor.fetchone()
                    referral_percent = row[0] if row else 20  # fallback
    
            # Split fee
            referrer_amount = amount * (referral_percent / 100)
            mfb_amount = amount - referrer_amount
    
            # Save to user_data for later use
            context.user_data['referrer_amount'] = referrer_amount
            context.user_data['mfb_amount'] = mfb_amount
    
            # 🧾 Prepare payment link
            payment_link = await self.payment_processor.generate_payment_link(
                user_id=user_id,
                amount=mfb_amount,
                purpose="etc_fee",
                context=context
            )
    
            if not payment_link:
                await query.edit_message_text("❌ Failed to generate payment link. Please try again later.")
                return
    
            # 💬 Message to user
            message = (
                f"*Step 6 of 8 – 💳 Pay MFB Share Now*\n\n"
                f"🧾 *ETC Fee Chosen:* {amount:,} USDT\n\n"
                f"🔹 *MFB Share ({100 - referral_percent}%):* {mfb_amount:,.2f} USDT\n"
                f"🔸 *Referrer Bonus ({referral_percent}%):* {referrer_amount:,.2f} USDT\n\n"
                "👉 *You’re about to pay only the MFB Share.*\n"
                "After this, you’ll be guided to pay your Referrer directly.\n\n"
                "*Click below to continue with payment:*"
            )
    
            buttons = [
                [InlineKeyboardButton("💳 Pay Now", url=payment_link)],
                [InlineKeyboardButton("✅ I've Paid", callback_data="check_mfb_payment_status")]
            ]
    
            await query.edit_message_text(
                text=message,
                reply_markup=InlineKeyboardMarkup(buttons),
                parse_mode=ParseMode.MARKDOWN
            )
    
        except Exception as e:
            logger.error(f"ETC Fee error (user {user_id}): {e}", exc_info=True)
            await query.edit_message_text("❌ An error occurred while processing your selection.")

    async def check_mfb_payment_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Verify MFB payment after ETC fee and proceed if successful"""
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
    
        try:
            mfb_amount = context.user_data.get("mfb_amount")
            if not mfb_amount:
                await query.edit_message_text("❌ Missing payment data. Please restart.")
                return
    
            # Regenerate tx_ref (same format used during payment)
            purpose = "etc_fee"
            tx_ref_prefix = f"MFB_{user_id}_{purpose}_"
            tx_ref = None
    
            # Best effort: find matching tx_ref from transaction table (in case user clicked "I've Paid" after a while)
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
                await query.edit_message_text("❌ No recent pending payment found. Please try again or reinitiate payment.")
                return
    
            # ✅ Verify payment
            is_verified = await self.payment_processor.verify_payment(tx_ref)
    
            if not is_verified:
                await query.edit_message_text("❌ Payment not verified yet. Please wait a moment and try again.")
                return
    
            # ✅ Mark payment as completed in DB
            async with get_async_db_connection() as db:
                await db.execute("""
                    UPDATE payment_transactions 
                    SET status = 'completed', verified_at = ?, raw_response = ?
                    WHERE tx_ref = ?
                """, (datetime.now(), "verified", tx_ref))  # "verified" here can later be replaced with actual JSON if needed
                await db.execute("""
                    UPDATE members SET 
                        last_payment_ref = ?, 
                        payment_method = 'flutterwave'
                    WHERE user_id = ?
                """, (tx_ref, user_id))
                await db.commit()
    
            # Move user to next stage
            await self.show_referrer_payment_prompt(update, context)
    
        except Exception as e:
            logger.error(f"Payment check error for user {user_id}: {e}", exc_info=True)
            await query.edit_message_text("❌ An error occurred while verifying your payment. Please try again later.")
    
    async def show_referrer_payment_prompt(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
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
                InlineKeyboardButton("🔄 Refresh Status", callback_data="check_referrer_payment_status")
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
    
            # Notify user and complete registration
            if action == 'confirm':
                await context.bot.send_message(
                    chat_id=user_id,
                    text="✅ Referrer confirmed your payment! Finalizing registration..."
                )
                await self.complete_registration(user_id, context)
            else:
                await context.bot.send_message(
                    chat_id=user_id,
                    text="❌ Referrer couldn't verify your payment. Please contact support."
                )
    
        except Exception as e:
            logger.error(f"Referrer confirmation error: {e}")
            await query.answer("⚠️ Error processing confirmation", show_alert=True)
    
    async def check_referrer_payment_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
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
            await self.complete_registration(user_id, context)
        elif status == 'denied':
            await query.edit_message_text(
                "❌ Payment not verified by referrer. Please contact support."
            )
        else:
            await query.answer("Still waiting for referrer confirmation...", show_alert=True)
        
    async def complete_registration(self, user_id: int, context: ContextTypes.DEFAULT_TYPE):
        try:
            user = await context.bot.get_chat(user_id)
    
            timezone = context.user_data.get("timezone")
            country = context.user_data.get("country")
            referrer_username = context.user_data.get("referrer_username")
    
            async with get_async_db_connection() as db:
                # Fetch values from context safely
                etc_fee = context.user_data.get("etc_fee", 0)
                referrer_amount = context.user_data.get("referrer_amount", 0)
                mfb_amount = context.user_data.get("mfb_amount", 0)
            
                await db.execute("""
                    UPDATE members
                    SET 
                        status = 'active',
                        timezone = ?,
                        country = ?,
                        link_expiry_date = date('now', '+1 year'),
                        etc_fee = ?,
                        referrer_amount = ?,
                        mfb_amount = ?
                    WHERE user_id = ?
                """, (timezone, country, etc_fee, referrer_amount, mfb_amount, user_id))
                await db.commit()
            
                async with db.execute("SELECT referrer_username FROM members WHERE user_id = ?", (user_id,)) as cursor:
                    row = await cursor.fetchone()
                    referrer_username = row[0] if row else "N/A"
                    
                fee_amount = etc_fee 
                await self.referral_system.update_bonus(
                    user_id=user_id,
                    source=f"subscription_fee_{fee_amount}",  # e.g. "subscription_fee_1000"
                    db=db  # Pass existing connection if in transaction
                )
                
                await self.referral_system.update_bonus(
                    user_id=user_id,
                    source="registration_complete",  # New action type
                    db=None
                )
    
            for admin_id in ADMIN_IDS:
                await context.bot.send_message(
                    chat_id=admin_id,
                    text=f"✅ *New member activated!*\n👤 User: @{user.username}\n🤝 Referrer: @{referrer_username}",
                    parse_mode="Markdown"
                )
    
            if referrer_username and referrer_username != "N/A":
                async with get_async_db_connection() as db:
                    async with db.execute("SELECT user_id FROM members WHERE username = ?", (referrer_username,)) as cursor:
                        row = await cursor.fetchone()
                        referrer_id = row[0] if row else None
    
                if referrer_id:
                    await context.bot.send_message(
                        chat_id=referrer_id,
                        text=f"🎉 Your referral @{user.username} just completed registration.",
                        parse_mode="Markdown"
                    )
    
            await context.bot.send_message(
                chat_id=user_id,
                text=(
                    "*Step 8 of 8 – Registration Complete!* 🎉\n\n"
                    "✅ Your referrer has confirmed your payment!\n"
                    "You are now a full MFB member.\n\n"
                    "🔒 Click below to request access to the private group:"
                ),
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔒 Request Access to Private Group", url=PRIVATE_GROUP_INVITE_LINK)]
                ]),
                parse_mode=ParseMode.MARKDOWN
            )
    
        except Exception as e:
            logger.warning(f"Could not send button link: {e}")
            
            await context.bot.send_message(
                chat_id=user_id,
                text=f"✅ Registration complete! Join here: {PRIVATE_GROUP_INVITE_LINK}",
                parse_mode="Markdown"
            )
    
    async def auto_approve_join_request(self, update: ChatJoinRequest, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.chat_join_request.from_user.id
        user_mention = f"[User {user_id}](tg://user?id={user_id})"

        try:
            # Check if user is active
            async with get_async_db_connection() as db:
                async with db.execute("""
                    SELECT 1 FROM members 
                    WHERE user_id = ? AND status = 'active'
                """, (user_id,)) as cursor:
                    if not await cursor.fetchone():
                        logger.warning(f"❌ Join request rejected - User {user_id} not active")

                        # Optional: notify user they need to complete registration first
                        try:
                            await context.bot.send_message(
                                chat_id=user_id,
                                text=(
                                    "⚠️ *Join Request Not Approved*\n\n"
                                    "Your account is not yet active in our system.\n"
                                    "Please complete the registration process first."
                                ),
                                parse_mode="Markdown"
                            )
                        except Exception as e:
                            logger.error(f"Could not notify user {user_id}: {e}")
                        return

            # Approve the request
            await context.bot.approve_chat_join_request(
                chat_id=self.group_id,
                user_id=user_id
            )
            logger.info(f"✅ Auto-approved join request for user {user_id}")

            # Optional success notification
            try:
                await context.bot.send_message(
                    chat_id=user_id,
                    text=(
                        "🎉 *Join Request Approved!*\n\n"
                        "You've been granted access to the private group.\n"
                        "We're excited to have you join our community!"
                    ),
                    parse_mode="Markdown"
                )
            except Exception as e:
                logger.error(f"Could not send welcome message to {user_id}: {e}")

        except Exception as e:
            logger.error(f"❌ Auto-approve failed for user {user_id}: {str(e)}", exc_info=True)
            # Optional error notification to admins
            try:
                await context.bot.send_message(
                    chat_id=ADMIN_IDS[0],
                    text=(
                        f"⚠️ *Join Approval Failed*\n\n"
                        f"Could not approve join request for {user_mention}:\n"
                        f"`{escape(str(e))}`"
                    ),
                    parse_mode="Markdown"
                )
            except Exception as admin_error:
                logger.error(f"Failed to notify admins: {admin_error}")

    async def track_member_approval(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            if not update.chat_member or not hasattr(update.chat_member, 'new_chat_member'):
                logger.warning("*Invalid chat member update received*")
                return

            result = update.chat_member
            user = result.new_chat_member.user
            chat_id = result.chat.id
            user_mention = f"[@{user.username or user.id}](tg://user?id={user.id})"

            if (hasattr(result, 'old_chat_member') and
                result.old_chat_member.status in ["left", "kicked", "restricted"] and
                result.new_chat_member.status == "member"):

                join_datetime = datetime.utcnow()
                join_date_str = join_datetime.strftime("%Y-%m-%d %H:%M:%S")
                expiry_date = (join_datetime + timedelta(days=365)).strftime("%Y-%m-%d")

                async with get_async_db_connection() as db:
                    async with db.execute("""
                        SELECT expiry_date, is_certified, is_paused
                        FROM members
                        WHERE user_id = ?
                        LIMIT 1
                    """, (user.id,)) as cursor:
                        existing_member = await cursor.fetchone()

                    if existing_member:
                        existing_expiry = existing_member[0]
                        try:
                            expiry_dt = datetime.strptime(existing_expiry, "%Y-%m-%d %H:%M:%S")
                        except ValueError:
                            expiry_dt = datetime.strptime(existing_expiry, "%Y-%m-%d")

                        is_active = expiry_dt > datetime.utcnow()

                        # 🟢 Returning ACTIVE member
                        if result.old_chat_member.status == "left" and is_active:
                            await db.execute("""
                                UPDATE members
                                SET last_active = datetime('now')
                                WHERE user_id = ?
                            """, (user.id,))
                            await db.commit()

                            await context.bot.send_message(
                                chat_id=user.id,
                                text="🔹 *Welcome back!* Your active subscription has been restored.",
                                parse_mode="Markdown"
                            )
                            return

                        # 🔄 Returning member with expired subscription → Renewing
                        elif result.old_chat_member.status == "left" and expiry_dt <= datetime.utcnow():
                            await db.execute("""
                                UPDATE members
                                SET join_date = ?, expiry_date = ?, last_active = datetime('now')
                                WHERE user_id = ?
                            """, (join_date_str, expiry_date, user.id))

                        # ❗ Returning after being kicked → Reset key data
                        elif result.old_chat_member.status == "kicked":
                            await db.execute("""
                                UPDATE members
                                SET username = ?, join_date = ?, expiry_date = ?,
                                    referrer_id = NULL, referrer_username = NULL,
                                    is_certified = FALSE, referral_tier = NULL,
                                    accepted_tos = FALSE, accepted_privacy = FALSE,
                                    acceptance_date = NULL, last_active = datetime('now')
                                WHERE user_id = ?
                            """, (user.username, join_date_str, expiry_date, user.id))

                    else:
                        # 🚨 New member not yet present in DB → Add them fresh
                        await db.execute("""
                            INSERT INTO members (
                                user_id, username, join_date, expiry_date,
                                accepted_tos, accepted_privacy, last_active
                            ) VALUES (?, ?, ?, ?, FALSE, FALSE, datetime('now'))
                        """, (user.id, user.username, join_date_str, expiry_date))

                    await db.commit()

                # ✅ Send welcome message and recognition
                welcome_text = (
                    f"👋 *Welcome to {result.chat.title}!*\n\n"
                    "✅ *You've been added successfully.*\n\n"
                    "⚠️ *Strictly adhere* to our Community Guidelines and Terms of Use "
                    "to avoid immediate suspension or ban.\n\n"
                    "👉 Please ensure your referrer promptly guides you through your onboarding "
                    "and certifies you.\n\n"
                    "📌 To complete your onboarding, send `/add_referrer` followed by "
                    "your referrer's username or ID here in DM."
                )

                await self.recognition.welcome_new_member(user, self.group_id)

                try:
                    await context.bot.send_message(
                        chat_id=user.id,
                        text=welcome_text,
                        parse_mode="Markdown"
                    )
                except Exception as e:
                    logger.error(f"❗ Could not DM user {user_mention}: {str(e)}")
                    # Notify admins about failed DM
                    await context.bot.send_message(
                        chat_id=ADMIN_IDS[0],
                        text=f"⚠️ *Failed to send welcome message*\n{user_mention}",
                        parse_mode="Markdown"
                    )

                # 📊 Metrics updates
                try:
                    async with get_async_db_connection() as db:
                        await self.metrics.update_community_metrics()
                        await db.commit()
                except Exception as e:
                    logger.error(f"Failed to update community metrics: {e}")

        except Exception as e:
            logger.error(f"*Error in track_member_approval:* {str(e)}", exc_info=True)
            await context.bot.send_message(
                chat_id=ADMIN_IDS[0],
                text=f"❌ *Member approval error:*\n`{escape(str(e))}`",
                parse_mode="Markdown"
            )

    def register_subscription_handlers(self, app: Application):
        """Register all handlers for subscription-related commands and callbacks."""
        handlers = [
            CommandHandler("add_me", self.add_me),
            CommandHandler("subscribe", self.subscribe),
            
            # TOS and onboarding flow
            CallbackQueryHandler(self.tos_button_handler, pattern="^(legal_age|terms_of_service|privacy_policy|accept_tos|requirements_not_met)$"),
            CallbackQueryHandler(self.check_username, pattern="^username_activated$"),
            CallbackQueryHandler(self.handle_country_selection, pattern="^country:"),
            
            # Payment flow handlers
            CallbackQueryHandler(self.handle_subscription_payment, pattern="^etc_fee_"),
            CallbackQueryHandler(self.check_mfb_payment_status, pattern="^check_payment_status$"),  # Renamed for clarity
            CallbackQueryHandler(self.show_referrer_payment_prompt, pattern="^pay_referrer$"),
            CallbackQueryHandler(self.check_referrer_payment_status, pattern="^check_referrer_status$"),  # Renamed for clarity
            CallbackQueryHandler(self.handle_referrer_confirmation, pattern="^payment_confirm_referrer_"),
            
            # Message handlers
            MessageHandler(filters.TEXT & (~filters.COMMAND) & filters.Regex(r'^@?[a-zA-Z0-9_]+$'), self.handle_referrer_input),
            
            # Chat member handlers
            ChatMemberHandler(self.track_member_approval, ChatMemberHandler.CHAT_MEMBER),
            ChatJoinRequestHandler(self.auto_approve_join_request),
        ]
    
        for handler in handlers:
            app.add_handler(handler)
