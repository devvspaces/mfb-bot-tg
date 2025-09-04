# module/referral.py
# Standard library

# Third-party
import datetime
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update
)
from telegram.constants import ParseMode
from typing import Any, Tuple
from telegram.ext import (
    CommandHandler,
    Application,
    ContextTypes,
    CallbackQueryHandler
)

# Intra-project
from core.config import logger
from core.constants import REFEERRAL_TIERS, REFERRAL_TIER_KEYS, REFERRAL_TIERS
from core.db_utils import (
    get_async_db_connection,
    db_fetchone
)
from core.helpers import refresh_username

class ReferralSystem:
    def __init__(self, bot):
        self.bot = bot

    def progress_bar(self, value, goal, length=10) -> str:
        """Generate a progress bar string representation"""
        filled = min(int(length * value / goal), length) if goal > 0 and value > 0 else 0
        return "█" * filled + "▒" * (length - filled)

    async def generate_referral_link(self, username: str) -> str:
        bot_username = "myfinancialbackbonebot"
        return f"https://t.me/{bot_username}?start=r={username}"

    # The command handler
    async def referral_link(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            user = update.effective_user
            user_id = user.id
            username = user.username
            await refresh_username(update.effective_user.id, update.effective_user.username)
    
            # Check if user is certified
            row = await db_fetchone("SELECT referral_tier FROM members WHERE user_id = ?", (user_id,))
            referral_tier = row["referral_tier"] if row else None

            if referral_tier != "certified":
                await update.message.reply_text(
                    "🚫 You need to be a *Certified 🎓 Member* to get a referral link.\n\n"
                    "Please complete certification to unlock your invite link.",
                    parse_mode=ParseMode.MARKDOWN
                )
                return
    
            # If certified, generate the referral link
            link = await self.generate_referral_link(username)
    
            await update.message.reply_text(
                f"🔗 *Your Referral Link*\n\n"
                f"Share this link to invite others to MFB:\n"
                f"`{link}`\n\n"
                "Anyone who joins via your link will be tagged as your referral. 💸",
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("📋 Open Link", url=link)]
                ])
            )
    
        except Exception as e:
            from core.config import logger
            logger.error(f"[referral_link] Error: {e}")
            await update.message.reply_text("❗ An error occurred while generating your referral link.")    
    
        async def invites(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
            user = update.effective_user
            args = context.args
            await refresh_username(update.effective_user.id, update.effective_user.username)
    
            # Check certification
            member = await db_fetchone("SELECT is_certified FROM members WHERE user_id = ?", (user.id,))
            if not member or not member["is_certified"]:
                await update.message.reply_text("❌ Only certified members can list invitees.")
                return
    
            if not args:
                # Show current invitees
                records = await db_fetchall("SELECT invitee_username FROM invites WHERE referrer_id = ?", (user.id,))
                if not records:
                    await update.message.reply_text("🤝 You haven’t added any invitees yet.\n\nUse this format:\n`/invites username1 username2 ...` (Max 5)", parse_mode=ParseMode.MARKDOWN)
                    return
    
                names = [f"• @{r['invitee_username']}" for r in records]
                text = "*Your Listed Invitees:*\n" + "\n".join(names)
                await update.message.reply_text(text, parse_mode=ParseMode.MARKDOWN)
                return
    
            # Add new invitees
            if len(args) > 5:
                await update.message.reply_text("⚠️ You can list a maximum of 5 usernames.")
                return
    
            new_usernames = [u.lstrip("@").lower() for u in args]
    
            # Fetch existing count
            existing = await db_fetchall("SELECT invitee_username FROM invites WHERE referrer_id = ?", (user.id,))
            existing_usernames = {r["invitee_username"] for r in existing}
    
            # Remove duplicates
            unique_new = [u for u in new_usernames if u not in existing_usernames]
    
            total_after = len(existing_usernames) + len(unique_new)
            if total_after > 5:
                await update.message.reply_text(f"⚠️ You can only add {5 - len(existing_usernames)} more invitee(s).")
                return
    
            for username in unique_new:
                await db_execute_safe(
                    "INSERT OR IGNORE INTO invites (referrer_id, invitee_username) VALUES (?, ?)",
                    (user.id, username)
                )
    
            await update.message.reply_text("✅ Invitees added successfully.")
    
    async def update_referral_counts(self, user_id: int, db=None):
        should_close = False
        if db is None:
            db = await get_async_db_connection().__aenter__()
            should_close = True
            await db.execute("BEGIN")
    
        try:
            # 🔹 Step 1: Fetch all members referred by this user
            async with db.execute("""
                SELECT referral_tier
                FROM members
                WHERE referrer_id = ?
                  AND user_id IS NOT NULL
            """, (user_id,)) as cursor:
                referrals = await cursor.fetchall()
    
            # 🔹 Step 2: Count how many referrals per tier (real)
            counts = {key: 0 for _, key in REFERRAL_TIER_KEYS}
            tier_keywords = {
                'circle_builder': 'circle',
                'bridge_builder': 'bridge',
                'clan_creator': 'clan',
                'tribe_master': 'tribe',
                'backbone_legend': 'backbone'
            }
    
            for (tier,) in referrals:
                if tier:
                    tier_lower = tier.lower()
                    for key, keyword in tier_keywords.items():
                        if keyword in tier_lower:
                            counts[f'referrals_{key}'] += 1
    
            real_referrals = len(referrals)
    
            # 🔹 Step 3: Fetch simulated referrals and calculate total
            row = await db_fetchone("SELECT simulated_referrals FROM members WHERE user_id = ?", (user_id,))
            simulated = row["simulated_referrals"] if row else 0
            total_referrals = real_referrals + simulated
    
            # 🔹 Step 4: Determine highest matching tier
            new_tier_key = 0
            for threshold in sorted(REFERRAL_TIERS.keys()):
                if total_referrals >= threshold:
                    new_tier_key = threshold
    
            new_tier_label = REFERRAL_TIERS.get(new_tier_key) if new_tier_key else None
    
            # 🔹 Step 5: Update referral stats and auto-upgrade tier
            await db.execute("""
                UPDATE members
                SET referral_count = ?,
                    total_referrals = ?,
                    simulated_referrals = ?,
                    referral_tier = ?,
                    referrals_circle_builder = ?,
                    referrals_bridge_builder = ?,
                    referrals_clan_creator = ?,
                    referrals_tribe_master = ?,
                    referrals_backbone_legend = ?
                WHERE user_id = ?
            """, (
                real_referrals,
                total_referrals,
                simulated,  # Save for tracking even if unchanged
                new_tier_label,
                counts['referrals_circle_builder'],
                counts['referrals_bridge_builder'],
                counts['referrals_clan_creator'],
                counts['referrals_tribe_master'],
                counts['referrals_backbone_legend'],
                user_id
            ))
    
            if should_close:
                await db.commit()
    
        except Exception as e:
            if should_close:
                await db.rollback()
            logger.error(f"Error updating referral counts for user {user_id}: {e}", exc_info=True)
            raise
    
        finally:
            if should_close:
                await db.close()

    async def can_refer_more(self, referrer_id: int) -> bool:
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT COUNT(*) 
                FROM members 
                WHERE referrer_id = ? AND is_certified = 0
            """, (referrer_id,)) as cursor:
                row = await cursor.fetchone()
                return row[0] < 5  # Limit to 5 uncertified referrals

    async def connect_mutual(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        requester = update.effective_user
        requester_id = requester.id

        # Validate input
        if not context.args or not context.args[0].startswith("@"):
            await update.message.reply_text("❌ Please use the format: /connect @username")
            return

        target_username = context.args[0][1:].strip()

        async with get_async_db_connection() as db:
            # Fetch requester and target info
            requester_row = await db_fetchone("SELECT referral_tier, total_referrals FROM members WHERE user_id = ?", (requester_id,))
            target_row = await db_fetchone("SELECT user_id, is_certified FROM members WHERE username = ?", (target_username,))

            if not requester_row or not requester_row["referral_tier"]:
                await update.message.reply_text("❌ Only tiered members can initiate mutual connections.")
                return
            if not target_row or not target_row["is_certified"]:
                await update.message.reply_text("❌ The specified user must be a certified member.")
                return

            target_id = target_row["user_id"]

            # Prevent self or duplicate connection
            if target_id == requester_id:
                await update.message.reply_text("❌ You cannot connect with yourself.")
                return

            existing = await db_fetchone("""
                SELECT status FROM mutual_connections 
                WHERE requester_id = ? AND target_id = ?
            """, (requester_id, target_id))
            if existing:
                if existing["status"] == "pending":
                    await update.message.reply_text("ℹ️ You already have a pending request to this user.")
                elif existing["status"] == "accepted":
                    await update.message.reply_text("✅ You are already connected with this user.")
                else:
                    await update.message.reply_text("⚠️ Previous request was declined.")
                return

            # Check referral cap
            mutual_count_row = await db_fetchone("""
                SELECT COUNT(*) as count FROM mutual_connections 
                WHERE requester_id = ? AND status = 'accepted'
            """, (requester_id,))
            if mutual_count_row["count"] >= requester_row["total_referrals"]:
                await update.message.reply_text("❌ You've reached your mutuals limit based on your referral count.")
                return

            # Store the request
            await db.execute("""
                INSERT INTO mutual_connections (requester_id, target_id, requested_at)
                VALUES (?, ?, ?)
            """, (requester_id, target_id, datetime.utcnow().isoformat()))
            await db.commit()

        # Send confirmation to the target user
        await context.bot.send_message(
            chat_id=target_id,
            text=(
                f"🔗 *Mutual Request from @{requester.username}*\n\n"
                "They’d like to connect with you as a mutual.\n"
                "Accept or Decline?"
            ),
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Accept", callback_data=f"accept_mutual:{requester_id}")],
                [InlineKeyboardButton("❌ Decline", callback_data=f"decline_mutual:{requester_id}")]
            ]),
            parse_mode=ParseMode.MARKDOWN
        )

        await update.message.reply_text(f"✅ Mutual request sent to @{target_username}")
        
    async def handle_mutual_response(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()

        action, requester_id = query.data.split(":")
        requester_id = int(requester_id)
        responder_id = query.from_user.id

        status = "accepted" if action == "accept_mutual" else "declined"

        async with get_async_db_connection() as db:
            await db.execute("""
                UPDATE mutual_connections
                SET status = ?, responded_at = ?
                WHERE requester_id = ? AND target_id = ?
            """, (status, datetime.utcnow().isoformat(), requester_id, responder_id))
            await db.commit()

        msg = "✅ Connection approved!" if status == "accepted" else "❌ Connection declined."
        await query.edit_message_text(msg)

    async def view_mutuals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id

        async with get_async_db_connection() as db:
            rows = await db.execute_fetchall("""
                SELECT m.username, m.referral_tier, m.join_date
                FROM mutual_connections mc
                JOIN members m ON mc.requester_id = m.user_id OR mc.target_id = m.user_id
                WHERE mc.status = 'accepted' AND (mc.requester_id = ? OR mc.target_id = ?)
                  AND m.user_id != ?
                LIMIT 144
            """, (user_id, user_id, user_id))

        if not rows:
            await update.message.reply_text("🤝 You have no mutuals yet.")
            return

        text = "*🤝 Your Mutual Connections:*\n\n"
        for i, row in enumerate(rows[:20], 1):
            text += f"{i}. @{row['username']} - {row['referral_tier'] or 'No Tier'} (Joined: {row['join_date'][:10]})\n"

        await update.message.reply_text(text.strip(), parse_mode=ParseMode.MARKDOWN)
    
    async def update_bonus(self, user_id: int, source: str, db=None):
        """Increase effective referral percent for user and referrer based on action source."""
    
        one_time_actions = {
            'financial_health', 'attempt_certify', 'pass_certify',
            'profile', 'search', 'verify_saving', 'verify_investment',
            'renewal', 'verify_others', 'registration_complete'
        }
    
        # Default increments
        increment_self = 0.01
        increment_referrer = 0.0001
    
        # Detect and parse fee-based bonus sources
        if (source.startswith("upgrade_fee_") or 
            source.startswith("renewal_fee_") or 
            source.startswith("subscription_fee_") or 
            source.startswith("upgrade_tier_")):
            try:
                fee_amount = int(source.split("_")[-1])  # Extract fee
                increment_self = round(0.001 * (fee_amount // 10), 5)     # 0.1% per 10 USDT
                increment_referrer = round(0.00001 * (fee_amount // 10), 5)  # 0.001% per 10 USDT
            except Exception as e:
                logger.error(f"Invalid fee amount in source '{source}' for user {user_id}: {e}")
                return
    
        elif source in one_time_actions:
            # For fixed one-time actions
            increment_self = 0.01
            increment_referrer = 0.0001
    
        should_close = False
        if db is None:
            db = await get_async_db_connection().__aenter__()
            should_close = True
    
        try:
            # Check if already rewarded (for one-time only)
            if source in one_time_actions:
                async with db.execute("""
                    SELECT 1 FROM bonus_activity_log WHERE user_id = ? AND activity = ?
                """, (user_id, source)) as cursor:
                    if await cursor.fetchone():
                        return  # Already rewarded
    
            # Fetch user and referrer info
            async with db.execute("""
                SELECT referral_percent, referrer_id FROM members WHERE user_id = ?
            """, (user_id,)) as cursor:
                row = await cursor.fetchone()
                if not row:
                    return
                current_percent, referrer_id = row
    
            # Cap self percent at 0.10 for ETC-related upgrades
            max_self = 0.10 if source.startswith("upgrade_fee_") or source.startswith("renewal_fee_") else 0.50
            new_self_percent = min(max_self, round(current_percent + increment_self, 5))
    
            await db.execute("""
                UPDATE members SET referral_percent = ? WHERE user_id = ?
            """, (new_self_percent, user_id))
    
            # Update referrer percent
            if referrer_id:
                async with db.execute("""
                    SELECT referral_percent FROM members WHERE user_id = ?
                """, (referrer_id,)) as cursor:
                    ref_row = await cursor.fetchone()
                    if ref_row:
                        ref_current = ref_row[0]
                        max_referrer = 0.001 if source.startswith("upgrade_fee_") or source.startswith("renewal_fee_") else 0.50
                        ref_new_percent = min(max_referrer, round(ref_current + increment_referrer, 5))
    
                        await db.execute("""
                            UPDATE members SET referral_percent = ? WHERE user_id = ?
                        """, (ref_new_percent, referrer_id))
    
            # Log one-time actions to prevent re-granting
            if source in one_time_actions:
                await db.execute("""
                    INSERT INTO bonus_activity_log (user_id, activity, timestamp)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                """, (user_id, source))
    
            if should_close:
                await db.commit()
    
        except Exception as e:
            logger.error(f"[update_bonus] Error updating for user {user_id}: {e}", exc_info=True)
            if should_close:
                await db.rollback()
        finally:
            if should_close:
                await db.close()
                
    async def award_referral_bonus(self, referrer_id: int, referral_fee: int, referral_percent: float):
        """Award referral bonus after applying ETC fee cap and checking project payout redirection."""
        try:
            async with get_async_db_connection() as db:
                # Fetch ETC fee cap
                etc_fee_row = await db_fetchone("SELECT etc_fee FROM members WHERE user_id = ?", (referrer_id,))
                referrer_fee_cap = etc_fee_row["etc_fee"] if etc_fee_row else 0

                # Calculate raw referral bonus
                raw_bonus = referral_fee * referral_percent / 100
                capped_bonus = min(raw_bonus, referrer_fee_cap)

                # Fetch any pending project payout for this user
                pending_row = await db_fetchone("""
                    SELECT remaining_amount, percent
                    FROM project_payouts
                    WHERE user_id = ? AND remaining_amount > 0
                """, (referrer_id,))

                if pending_row:
                    remaining_amount, percent = pending_row
                    mfb_share = referral_fee - capped_bonus

                    # Deduct from MFB share as repayment
                    redirect_amount = min(mfb_share, remaining_amount)

                    # Credit user with redirected amount + bonus
                    total_credit = capped_bonus + float(redirect_amount)

                    await db.execute("""
                        UPDATE members
                        SET balance = COALESCE(balance, 0) + ?
                        WHERE user_id = ?
                    """, (total_credit, referrer_id))

                    # Update remaining amount
                    await db.execute("""
                        UPDATE project_payouts
                        SET remaining_amount = remaining_amount - ?
                        WHERE user_id = ?
                    """, (redirect_amount, referrer_id))

                    # Deduct redirected amount from donation pool
                    await db.execute("""
                        UPDATE stats
                        SET total_donations = total_donations - ?
                    """, (redirect_amount,))

                    logger.info(f"Redirected {redirect_amount} USDT to {referrer_id} from MFB share for project payout.")

                else:
                    # No redirection, credit only the bonus
                    await db.execute(
                        "UPDATE members SET balance = COALESCE(balance, 0) + ? WHERE user_id = ?",
                        (capped_bonus, referrer_id)
                    )

                await db.commit()

        except Exception as e:
            logger.error(f"[award_referral_bonus] Error crediting bonus to user {referrer_id}: {e}", exc_info=True)
            raise
    
    async def dashboard(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        try:
            async with get_async_db_connection() as db:
                await self.update_referral_counts(user_id, db)
    
                # Fetch user data
                async with db.execute("""
                    SELECT 
                        username, 
                        join_date, 
                        expiry_date, 
                        referrer_username,
                        is_certified, 
                        COALESCE(referral_tier, 'No Tier Yet'),
                        COALESCE(real_referrals, 0), 
                        COALESCE(simulated_referrals, 0),
                        COALESCE(real_referrals, 0) + COALESCE(simulated_referrals, 0) as total_referrals,
                        COALESCE(referrals_circle_builder, 0),
                        COALESCE(referrals_bridge_builder, 0),
                        COALESCE(referrals_clan_creator, 0),
                        COALESCE(referrals_tribe_master, 0),
                        COALESCE(referrals_backbone_legend, 0),
                        COALESCE(etc_fee, 0),
                        COALESCE(etc_fee_upgrade_date, ''),
                        COALESCE(past_etc_fee, 0)
                    FROM members 
                    WHERE user_id = ?
                """, (user_id,)) as cursor:
                    user_data = await cursor.fetchone()
    
                if not user_data:
                    await update.message.reply_text("❌ Profile not found. Use /subscribe to register.")
                    return
    
                (
                    username, join_date, expiry_date, referrer,
                    certified, tier,
                    real_refs, simulated_refs, total_refs,
                    circle_refs, bridge_refs, clan_creator_refs,
                    tribe_master_refs, backbone_refs,
                    etc_fee, upgrade_date, past_etc_fee
                ) = user_data

    
                if not certified:
                    await update.message.reply_text(
                        "*🔒 Certification Required*\n\n"
                        "You are not yet certified. Please complete your certification test.",
                        parse_mode=ParseMode.MARKDOWN
                    )
                    return
    
                # Handle ETC fee upgrade grace period
                from datetime import datetime, timedelta
                try:
                    if upgrade_date:
                        upgrade_dt = datetime.strptime(upgrade_date, "%Y-%m-%d")
                        days_since_upgrade = (datetime.utcnow() - upgrade_dt).days
                        if days_since_upgrade < 7:
                            capped_fee = past_etc_fee
                            upgrade_note = f" _(Upgrade takes effect in {7 - days_since_upgrade} days)_"
                        else:
                            capped_fee = etc_fee
                            upgrade_note = ""
                    else:
                        capped_fee = etc_fee
                        upgrade_note = ""
                except Exception:
                    capped_fee = etc_fee
                    upgrade_note = ""
    
                capped_bonus = capped_fee * 5
    
                # Uncertified referrals count
                async with db.execute("""
                    SELECT COUNT(*) FROM members
                    WHERE referrer_username = ? AND is_certified = 0
                """, (username,)) as unc_cursor:
                    uncertified_count = (await unc_cursor.fetchone())[0]
    
                tier_display = tier if tier != 'No Tier Yet' else "🚀 New Member"
                remaining_days = (datetime.strptime(expiry_date, "%Y-%m-%d") - datetime.utcnow()).days
    
                counts = {
                    'referrals_circle_builder': circle_refs,
                    'referrals_bridge_builder': bridge_refs,
                    'referrals_clan_creator': clan_creator_refs,
                    'referrals_tribe_master': tribe_master_refs,
                    'referrals_backbone_legend': backbone_refs,
                }
    
                async with db.execute("SELECT referral_percent FROM members WHERE user_id = ?", (user_id,)) as cursor:
                    row = await cursor.fetchone()
                    total_percent = row[0] if row else 0.0
    
                uncertified_line = (
                    f"• *Uncertified Referrals:* ❗*{uncertified_count}* (max allowed: 5)"
                    if uncertified_count >= 5
                    else f"• Uncertified Referrals: {uncertified_count} (max allowed: 5)"
                )
    
                # System owner block
                async with db.execute("SELECT value FROM settings WHERE key = 'system_owner_username'") as cursor:
                    setting = await cursor.fetchone()
                    system_owner_username = setting[0] if setting else None
    
                is_owner = (username == system_owner_username)
                system_metrics_block = ""
    
                if is_owner:
                    # Count number of direct referrals
                    async with db.execute("""
                        SELECT COUNT(*) FROM members
                        WHERE referrer_username = ?
                    """, (system_owner_username,)) as cursor:
                        cofounder_count = (await cursor.fetchone())[0]
    
                    # Total ETC_FEE from all certified members
                    async with db.execute("""
                        SELECT SUM(etc_fee) FROM members
                        WHERE is_certified = 1
                    """) as cursor:
                        total_paid = (await cursor.fetchone())[0] or 0
    
                    mfb_share = round(total_paid * 1.0, 2)
    
                    system_metrics_block = f"""
    👑 *System Owner Dashboard*
    • Co-founders Added: {cofounder_count}/5
    • Total Certified Members: {total_refs}
    • Total Subscription Fees: {total_paid} USDT
    • MFB Share: {mfb_share} USDT
    """
    
                # Final dashboard output
                text = fr"""
    *🏆 Member Dashboard*
    
    👤 *Username:* @{username or 'N/A'}
    🎖️ *Referral Tier:* {tier_display}
    📅 *Joined:* {join_date[:10] if join_date else 'N/A'}
    ⏳ *Expires:* {expiry_date or 'N/A'} 
    ({max(0, remaining_days)} days left)
    👥 *Referrer:* @{referrer or 'None'}
    🔐 *Status:* ✅ Certified
    
    ⚙️ *ETC_FEE:* {etc_fee} USDT
    💼 *Referral Bonus Cap:* {capped_bonus} USDT{upgrade_note}
    
    📊 *Referral Stats:*
    • Total Referrals: {total_refs}
      └ Real: {real_refs} | Simulated: {simulated_refs}
    {uncertified_line}
    • Circle Builders: {circle_refs}
    • Bridge Builders: {bridge_refs}
    • Clan Creators: {clan_creator_refs}
    • Tribe Masters: {tribe_master_refs}
    • Backbone Legends: {backbone_refs}
    
    💰 *Bonus Rate Breakdown:*
    • • Effective Referral Bonus: {round(total_percent * 100, 2)}%
    
    {system_metrics_block.strip()}
    """
                await update.message.reply_text(
                    text.strip(),
                    parse_mode=ParseMode.MARKDOWN,
                    disable_web_page_preview=True
                )
    
        except Exception as e:
            logger.error(f"Dashboard error for {user_id}: {e}", exc_info=True)
            await update.message.reply_text("⚠️ Couldn't load dashboard. Please try again later.")
    
    def register_referral_handlers(self, app: Application):
        app.add_handler(CommandHandler("referral_link", self.referral_link))
        app.add_handler(CommandHandler("invites", self.invites))
        app.add_handler(CommandHandler("connect", self.connect_mutual))
        app.add_handler(CommandHandler("mutuals", self.view_mutuals))
        app.add_handler(CommandHandler("dashboard", self.dashboard))
        app.add_handler(CallbackQueryHandler(self.handle_mutual_response, pattern="^(accept_mutual|decline_mutual):"))
