import time
from datetime import datetime
from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.ext import CommandHandler, ContextTypes, CallbackQueryHandler
from telegram.constants import ParseMode
from telegram.helpers import escape_markdown
from core.config import logger
from core.db_utils import db_execute_safe, db_fetchall, db_fetchone

# Helper functions
async def get_member(user_id: int):
    """Get member data by user_id"""
    return await db_fetchone("SELECT * FROM members WHERE user_id = ?", (user_id,))

def format_unix_date(unix_timestamp):
    """Format unix timestamp to readable date"""
    if not unix_timestamp:
        return "Unknown"
    try:
        return datetime.fromtimestamp(unix_timestamp).strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError):
        return "Invalid Date"

class HelpRequests:
    def __init__(self, db_name: str):
        self.db_name = db_name

    async def sending_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            user = update.effective_user
            user_id = user.id
            args = context.args

            # ✅ Check user tier
            tier_row = await db_fetchone("SELECT referral_tier FROM members WHERE user_id = ?", (user_id,))
            allowed_tiers = {"Clan Creator", "Tribe Master", "Backbone Legend"}

            if not tier_row or tier_row["referral_tier"] not in allowed_tiers:
                await update.message.reply_text(
                    "🚫 Only members from the *Clan Creator* tier upward can use this feature.",
                    parse_mode=ParseMode.MARKDOWN
                )
                return

            if len(args) < 3:
                await update.message.reply_text(
                    "Usage:\n/sending_help @username 30 days 1000\n(Amount in USDT)"
                )
                return

            seeker_username = args[0].lstrip('@')
            duration_text = args[1]
            
            try:
                amount = int(args[2])
            except ValueError:
                await update.message.reply_text("❌ Invalid amount. Please provide a number.")
                return

            description = " ".join(args[3:]).strip() if len(args) > 3 else None

            if description and len(description) > 140:
                await update.message.reply_text("⚠️ Description should be 140 characters or fewer.")
                return

            # Validate duration (e.g. "30 days")
            try:
                duration_parts = duration_text.split()
                if len(duration_parts) != 2 or duration_parts[1].lower() != 'days':
                    raise ValueError
                duration_days = int(duration_parts[0])
                if duration_days <= 0:
                    raise ValueError

                # Get seeker's subscription expiry timestamp
                seeker_data = await db_fetchone(
                    "SELECT expiry_date FROM members WHERE username = ?",
                    (seeker_username,)
                )
                if not seeker_data or not seeker_data["expiry_date"]:
                    await update.message.reply_text("❌ Unable to verify seeker's subscription status.")
                    return

                now = int(time.time())
                # Assuming expiry_date is stored as unix timestamp
                try:
                    expiry_timestamp = int(seeker_data["expiry_date"])
                    remaining_days = (expiry_timestamp - now) // 86400
                except (ValueError, TypeError):
                    remaining_days = 365  # Default fallback

                if duration_days > remaining_days:
                    await update.message.reply_text(
                        f"❌ Duration exceeds seeker's subscription period.\n"
                        f"Hint: {remaining_days} day(s) left on their subscription."
                    )
                    return

            except ValueError:
                await update.message.reply_text("❌ Invalid duration. Please use a format like: 30 days")
                return

            # Confirm seeker is eligible to receive help
            seeker = await db_fetchone("SELECT user_id, referral_tier, etc_fee FROM members WHERE username = ?", (seeker_username,))
            if not seeker:
                await update.message.reply_text("❌ Member not found.")
                return

            allowed_seeker_tiers = {"Bridge Builder", "Clan Creator", "Tribe Master", "Backbone Legend"}

            if not seeker["referral_tier"] or seeker["referral_tier"] not in allowed_seeker_tiers:
                await update.message.reply_text("❌ This member is not eligible to receive help.")
                return

            # 🛑 Concurrency rule: Cannot give help while receiving
            currently_receiving = await db_fetchone(
                "SELECT 1 FROM help_agreements WHERE seeker_id = ? AND status IN ('pending', 'accepted')",
                (user_id,)
            )
            if currently_receiving:
                await update.message.reply_text("⚠️ You are currently receiving help and cannot give help at the same time.")
                return

            # Fetch number of times member has given and received help
            given_count = await db_fetchone(
                "SELECT COUNT(*) as total FROM help_agreements WHERE helper_id = ? AND status = 'confirmed'",
                (user_id,)
            )
            received_count = await db_fetchone(
                "SELECT COUNT(*) as total FROM help_agreements WHERE seeker_id = ? AND status = 'confirmed'",
                (user_id,)
            )
            times_given = given_count["total"] if given_count else 0
            times_received = received_count["total"] if received_count else 0

            if times_given <= times_received:
                # Restrict recipient pool to referrer and referrals
                scope_note = (
                    "You can currently only receive help from your referrer or referrals. "
                    "Grow your giving history to unlock wider support."
                )
            else:
                role = seeker.get("referral_tier", "")
                country = seeker.get("country", "")
                scope_note = ""
                if role in ["Clan Creator", "Tribe Master", "Backbone Legend"]:
                    scope_note = (
                        "✅ You are eligible to receive help from your referrer's referrer and referrals' referrals."
                    )
                if role in ["Tribe Master", "Backbone Legend"]:
                    scope_note += f"\n✅ You can also receive help from anyone in your country ({country})."
                if role == "Backbone Legend":
                    scope_note += "\n🌍 As a Backbone Legend, you can receive help from anyone across the community."

            if scope_note:
                await update.message.reply_text(scope_note)

            # ⏳ Seeker 7-day cooldown
            recent_confirmed = await db_fetchone(
                "SELECT repaid_at FROM help_agreements WHERE seeker_id = ? AND status = 'confirmed' ORDER BY repaid_at DESC LIMIT 1",
                (seeker["user_id"],)
            )
            if recent_confirmed and recent_confirmed["repaid_at"]:
                days_passed = (int(time.time()) - recent_confirmed["repaid_at"]) // 86400
                if days_passed < 7:
                    await update.message.reply_text(
                        f"⏳ This member must wait {7 - days_passed} more day(s) before they can receive help again."
                    )
                    return

            # Helper 7-day cooldown
            last_given = await db_fetchone(
                "SELECT confirmed_at FROM help_agreements WHERE helper_id = ? AND status = 'confirmed' ORDER BY confirmed_at DESC LIMIT 1",
                (user_id,)
            )
            if last_given and last_given["confirmed_at"]:
                gap_days = (int(time.time()) - last_given["confirmed_at"]) // 86400
                if gap_days < 7:
                    await update.message.reply_text(
                        f"⏳ You must wait {7 - gap_days} more day(s) before you can help again."
                    )
                    return

            # Help Cap
            given_count_row = await db_fetchone(
                "SELECT COUNT(*) as total FROM help_agreements WHERE helper_id = ? AND status = 'confirmed'",
                (seeker["user_id"],)
            )
            given_count_val = given_count_row["total"] if given_count_row else 0
            max_allowed = seeker["etc_fee"] * (given_count_val or 1)

            if amount > max_allowed:
                await update.message.reply_text(f"⚠️ This member's help cap is {max_allowed:,} USDT based on their help history.")
                return

            # One active help per helper/seeker
            active_helps = await db_fetchone(
                "SELECT COUNT(*) as total FROM help_agreements WHERE helper_id = ? AND status IN ('pending', 'accepted')",
                (user_id,)
            )
            if active_helps and active_helps["total"] >= 1:
                await update.message.reply_text("⚠️ You can only help one member at a time.")
                return

            existing = await db_fetchone(
                "SELECT * FROM help_agreements WHERE seeker_id = ? AND status IN ('pending', 'accepted')",
                (seeker["user_id"],)
            )
            if existing:
                await update.message.reply_text("⚠️ This user already has a pending or active help offer.")
                return

            now = int(time.time())
            deadline = now + duration_days * 86400
            await db_execute_safe(
                """
                INSERT INTO help_agreements (seeker_id, helper_id, amount, duration_days, confirmed_at, deadline_at, status)
                VALUES (?, ?, ?, ?, ?, ?, 'pending')
                """,
                (seeker["user_id"], user_id, amount, duration_days, now, deadline)
            )

            keyboard = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("✅ Accept Help", callback_data=f"accept_help:{user_id}:{amount}"),
                    InlineKeyboardButton("❌ Decline", callback_data=f"decline_help:{user_id}")
                ]
            ])
            await context.bot.send_message(
                chat_id=seeker["user_id"],
                text=(
                    f"🤝 *Help Offer Received!*\n"
                    f"@{user.username} wants to assist you with {amount} USDT.\n"
                    f"Repay within {duration_days} day(s). Accept?"
                ),
                parse_mode=ParseMode.MARKDOWN,
                reply_markup=keyboard
            )
            await update.message.reply_text("📩 Help request sent. Awaiting recipient's response.")

        except Exception as e:
            logger.error(f"[sending_help] Error: {e}")
            await update.message.reply_text("❌ An error occurred.")

    async def help_button_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        data = query.data

        try:
            if data.startswith("accept_help"):
                helper_id, amount = data.split(":")[1:]
                seeker_id = query.from_user.id

                active = await db_fetchone(
                    "SELECT 1 FROM help_agreements WHERE seeker_id = ? AND status IN ('pending', 'accepted')",
                    (seeker_id,)
                )
                if active:
                    await query.edit_message_text("⚠️ You already have an active help pending.")
                    return

                # Store confirmation timestamp and update status
                await db_execute_safe(
                    """
                    UPDATE help_agreements 
                    SET status = 'accepted', confirmed_at = ?
                    WHERE seeker_id = ? AND helper_id = ? AND status = 'pending'
                    """,
                    (int(time.time()), seeker_id, int(helper_id))
                )

                keyboard = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("💸 Confirm Payment Sent", callback_data=f"confirm_sent:{seeker_id}"),
                        InlineKeyboardButton("❌ Cancel Help", callback_data=f"cancel_help:{seeker_id}")
                    ]
                ])
                await context.bot.send_message(
                    chat_id=int(helper_id),
                    text=(
                        f"✅ Your help offer has been accepted by @{query.from_user.username}.\n"
                        f"Please send the help and then confirm via the bot."
                    ),
                    reply_markup=keyboard
                )
                await query.edit_message_text("You've accepted the help. Await payment.")

            elif data.startswith("decline_help"):
                helper_id = int(data.split(":")[1])
                seeker_id = query.from_user.id
                await db_execute_safe(
                    "UPDATE help_agreements SET status = 'declined' WHERE seeker_id = ? AND helper_id = ? AND status = 'pending'",
                    (seeker_id, helper_id)
                )
                await context.bot.send_message(
                    chat_id=helper_id,
                    text=f"❌ @{query.from_user.username} declined your offer."
                )
                await query.edit_message_text("You've declined the help.")

            elif data.startswith("cancel_help"):
                seeker_id = int(data.split(":")[1])
                helper_id = update.effective_user.id
                agreement = await db_fetchone(
                    "SELECT status FROM help_agreements WHERE helper_id = ? AND seeker_id = ?",
                    (helper_id, seeker_id)
                )
                if agreement and agreement["status"] == "accepted":
                    await query.edit_message_text("❌ You can't cancel — payment already marked sent.")
                    return
                await db_execute_safe(
                    "UPDATE help_agreements SET status = 'declined' WHERE helper_id = ? AND seeker_id = ? AND status = 'pending'",
                    (helper_id, seeker_id)
                )
                await query.edit_message_text("❌ Help offer cancelled.")

        except Exception as e:
            logger.error(f"[help_button_handler] Error: {e}")
            await query.edit_message_text("⚠️ Something went wrong.")

    async def extend_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            user = update.effective_user
            args = context.args
            if len(args) != 2 or not args[0].startswith("@"):
                await update.message.reply_text("❗ Usage: /extend_help @username 3days")
                return

            seeker_username = args[0][1:]
            days = int(args[1].lower().replace("days", "").replace("day", ""))

            seeker = await db_fetchone("SELECT user_id FROM members WHERE username = ?", (seeker_username,))
            if not seeker:
                await update.message.reply_text("❌ User not found.")
                return

            agreement = await db_fetchone(
                "SELECT * FROM help_agreements WHERE helper_id = ? AND seeker_id = ? AND status = 'accepted'",
                (user.id, seeker["user_id"])
            )
            if not agreement:
                await update.message.reply_text("⚠️ No active help agreement found.")
                return

            new_deadline = agreement["deadline_at"] + (days * 86400)
            await db_execute_safe(
                "UPDATE help_agreements SET deadline_at = ?, extended_days = extended_days + ? WHERE id = ?",
                (new_deadline, days, agreement["id"])
            )
            await update.message.reply_text("📅 Repayment deadline extended.")
            await context.bot.send_message(
                chat_id=seeker["user_id"],
                text=f"⏳ Your repayment deadline has been extended by {days} day(s)."
            )
        except Exception as e:
            logger.error(f"[extend_help] Error: {e}")
            await update.message.reply_text("❌ Failed to extend deadline.")
    
    async def my_backbone(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        member = await get_member(user_id)
        if not member:
            return await update.message.reply_text("❌ Member not found.")

        # Fetch pending helps received
        received = await db_fetchall("""
            SELECT h.helper_id, h.duration_days, h.deadline_at, h.status,
                   m.username
            FROM help_agreements h
            JOIN members m ON h.helper_id = m.user_id
            WHERE h.seeker_id = ? AND h.repaid_at IS NULL
            ORDER BY h.deadline_at ASC
        """, (user_id,))

        # Fetch pending helps given
        given = await db_fetchall("""
            SELECT h.seeker_id, h.duration_days, h.deadline_at, h.status,
                   m.username
            FROM help_agreements h
            JOIN members m ON h.seeker_id = m.user_id
            WHERE h.helper_id = ? AND h.repaid_at IS NULL
            ORDER BY h.deadline_at ASC
        """, (user_id,))

        # Credit score logic
        cred = "✅"
        overdue = await db_fetchone("""
            SELECT (julianday('now') - julianday(datetime(deadline_at, 'unixepoch'))) AS days_late
            FROM help_agreements
            WHERE seeker_id = ? AND status = 'accepted' AND repaid_at IS NULL
        """, (user_id,))
        if overdue and overdue.get("days_late", 0) > 0:
            cred = f"😐 -{int(overdue['days_late'])}"
        else:
            repaid = await db_fetchone("""
                SELECT COUNT(*) as total FROM help_agreements
                WHERE seeker_id = ? AND status = 'confirmed'
            """, (user_id,))
            given_confirmed = await db_fetchone("""
                SELECT COUNT(*) as total FROM help_agreements
                WHERE helper_id = ? AND status = 'confirmed'
            """, (user_id,))
            repaid_total = repaid["total"] if repaid and "total" in repaid else 0
            given_total = given_confirmed["total"] if given_confirmed and "total" in given_confirmed else 0
            cred = f"✅ {repaid_total}x 🎁 {given_total}x"

        # Help cap (max_allowed)
        max_allowed = member.get("max_allowed", 0)
        etc_fee = member.get("etc_fee", 0)

        # Compose response
        lines = []

        # Pending received help
        if received:
            lines.append("🤝 *Pending Help You Received*\n")
            for h in received:
                lines.append(
                    f"[{h['username']}](tg://user?id={h['helper_id']}) helped you for {h['duration_days']} day(s).\n"
                    f"Deadline: *{format_unix_date(h['deadline_at'])}*\n"
                    f"Status: *{h['status'].upper()}*\n"
                )

        # Pending helps given
        if given:
            lines.append("🎁 *Pending Helps You've Given*\n")
            for h in given:
                lines.append(
                    f"[{h['username']}](tg://user?id={h['seeker_id']}) received help for {h['duration_days']} day(s).\n"
                    f"Deadline: *{format_unix_date(h['deadline_at'])}*\n"
                    f"Status: *{h['status'].upper()}*\n"
                )

        # Credit Score summary
        lines.append("📊 *Credit Score*\n")
        lines.append(f"ETC Fee: {etc_fee} USDT")
        lines.append(f"Helps Received: 🤝 {member.get('help_received_count', 0)}")
        lines.append(f"Repaid On Time: 👍🏾 {member.get('repaid_on_time_count', 0)}")
        lines.append(f"Helps Given: 🎁 {member.get('help_given_count', 0)}")
        lines.append(f"Pending Repayment: ⏳ {member.get('pending_repay_count', 0)}")
        lines.append(f"Max. Help Eligible: {max_allowed} USDT")
        lines.append(f"Cred = \"{cred}\"")

        await update.message.reply_text("\n\n".join(lines), parse_mode=ParseMode.MARKDOWN)

    async def member_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        try:
            if not context.args or not context.args[0].startswith("@"): 
                await update.message.reply_text("❗ Usage: /member_status @username", parse_mode=ParseMode.MARKDOWN)
                return

            username = context.args[0][1:]
            member = await db_fetchone("SELECT * FROM members WHERE username = ?", (username,))
            if not member:
                await update.message.reply_text("🔍 No member found with that username.")
                return

            referrer_username = "Unknown"
            grand_referrer = "Unknown"

            # Referrer
            if member["referrer_id"]:
                referrer = await db_fetchone("SELECT username FROM members WHERE user_id = ?", (member["referrer_id"],))
                if referrer:
                    referrer_username = referrer["username"]
                    # Referrer's Referrer
                    grand_ref = await db_fetchone("""
                        SELECT username FROM members 
                        WHERE user_id = (SELECT referrer_id FROM members WHERE username = ?)
                    """, (referrer_username,))
                    if grand_ref:
                        grand_referrer = grand_ref["username"]

            # Credit Score
            cred = "✅"
            overdue = await db_fetchone("""
                SELECT (julianday('now') - julianday(datetime(deadline_at, 'unixepoch'))) AS days_late
                FROM help_agreements
                WHERE seeker_id = ? AND status = 'accepted' AND repaid_at IS NULL
            """, (member["user_id"],))
            
            if overdue and overdue.get("days_late") is not None and overdue["days_late"] > 0:
                cred = f"😐 -{int(overdue['days_late'])}"
            else:
                repaid = await db_fetchone("""
                    SELECT COUNT(*) as total 
                    FROM help_agreements 
                    WHERE seeker_id = ? AND status = 'confirmed'
                """, (member["user_id"],))
                given = await db_fetchone("""
                    SELECT COUNT(*) as total 
                    FROM help_agreements 
                    WHERE helper_id = ? AND status = 'confirmed'
                """, (member["user_id"],))
                repaid_total = repaid["total"] if repaid and "total" in repaid else 0
                given_total = given["total"] if given and "total" in given else 0
                cred = f"✅ {repaid_total}x 🎁 {given_total}x"

            def safe_escape(name: str):
                return escape_markdown(name, version=2) if name != "Unknown" else name

            await update.message.reply_text(
                f"👤 @{safe_escape(username)}'s Referral Chain:\n"
                f"• Referrer: @{safe_escape(referrer_username)}\n"
                f"• Referrer's Referrer: @{safe_escape(grand_referrer)}\n"
                f"• Cred: {cred}\n\n"
                f"✅ = Times they repaid help\n🎁 = Times they helped others\n"
                f"😐 = Days late in repaying help",
                parse_mode=ParseMode.MARKDOWN_V2
            )

        except Exception as e:
            logger.error(f"[member_status] Error: {e}")
            await update.message.reply_text("❌ Unable to retrieve referral chain.")

    def register_help_handlers(self, app):
        app.add_handler(CommandHandler("sending_help", self.sending_help))
        app.add_handler(CommandHandler("extend_help", self.extend_help))
        app.add_handler(CommandHandler("my_backbone", self.my_backbone))
        app.add_handler(CommandHandler("member_status", self.member_status))
        app.add_handler(CallbackQueryHandler(self.help_button_handler, pattern=r"^(accept_help|decline_help|confirm_sent|cancel_help):"))