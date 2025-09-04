# module/donation.py

from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, CommandHandler, MessageHandler, CallbackQueryHandler, filters
from telegram.constants import ParseMode
from telegram.helpers import escape_markdown

from core.helpers import refresh_username
from module.payment import PaymentProcessor
from module.referral import ReferralSystem
from core.config import logger, SUPPORT_GROUP_ID, PROJECT_REQUIREMENTS_URL
from core.db_utils import get_async_db_connection, db_fetchone

class DonationFlow:
    def __init__(self, group_id: int, referral_system: ReferralSystem, payment_processor: PaymentProcessor):
        self.group_id = group_id
        self.payment_processor = payment_processor
        self.referral_system = referral_system

    async def start_donation_intro(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        async with get_async_db_connection() as db:
            async with db.execute("SELECT SUM(amount) as total FROM donations") as cursor:
                donated = (await cursor.fetchone())["total"] or 0
    
            async with db.execute("SELECT SUM(amount_usdt) as total FROM donation_deductions") as cursor:
                deducted = (await cursor.fetchone())["total"] or 0
    
        total_available = max(donated - deducted, 0)
    
        message = (
            "*💝 Support the Community*\n\n"
            "Your donation helps us fund:\n"
            "• 🏫 Offline training for members\n"
            "• 📦 Community relief & outreach\n"
            "• 💡 Member-led community projects\n"
            "• 🛠️ Operational growth and stability\n\n"
            f"*Donation Pool Balance:* {total_available:.2f} USDT\n\n"
            "You can donate any amount — big or small — to support the mission.\n"
            "To submit a project for support, use /projects\n\n"
            "*Reply with the amount (USDT) you'd like to donate.*"
        )
        await update.message.reply_text(message, parse_mode=ParseMode.MARKDOWN)
        context.user_data["awaiting_donation_amount"] = True
    
    
    async def handle_donation_amount(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.user_data.get("awaiting_donation_amount"):
            return
    
        try:
            amount = int(update.message.text.replace(",", ""))
            if amount <= 0:
                raise ValueError
    
            context.user_data["awaiting_donation_amount"] = False
            user_id = update.effective_user.id
    
            payment_link = await self.payment_processor.generate_payment_link(
                user_id=user_id,
                amount=amount,
                purpose="donation",
                context=context
            )
    
            if not payment_link:
                await update.message.reply_text("❌ Could not generate payment link. Please try again.")
                return
    
            await update.message.reply_text(
                f"💳 *Donate {amount:,} USDT via Flutterwave*",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("Donate Now", url=payment_link)],
                    [InlineKeyboardButton("✅ I've Donated", callback_data="verify_donation")]
                ]),
                parse_mode=ParseMode.MARKDOWN
            )
    
        except Exception:
            await update.message.reply_text("❌ Please enter a valid amount (e.g., 5000)")
    
    
    async def handle_donation_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id
    
        tx_ref = None
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT tx_ref FROM payment_transactions
                WHERE user_id = ? AND purpose = 'donation' AND status = 'pending'
                ORDER BY rowid DESC LIMIT 1
            """, (user_id,)) as cursor:
                row = await cursor.fetchone()
                if row:
                    tx_ref = row["tx_ref"]
    
        if not tx_ref:
            await query.edit_message_text("❌ No recent donation found. Please try again.")
            return
    
        verified = await self.payment_processor.verify_payment(tx_ref)
    
        if not verified:
            await query.edit_message_text("❌ Payment not yet verified. Please wait a moment and try again.")
            return
    
        async with get_async_db_connection() as db:
            await db.execute("""
                UPDATE payment_transactions 
                SET status = 'completed', verified_at = ?, raw_response = ?
                WHERE tx_ref = ?
            """, (datetime.now(), "verified", tx_ref))
            await db.commit()
    
        await self.verify_donation_payment(update, context, tx_ref)
    
    
    async def verify_donation_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE, tx_ref: str):
        user_id = update.effective_user.id
        await refresh_username(update.effective_user.id, update.effective_user.username)
    
        try:
            async with get_async_db_connection() as db:
                # ✅ Get donation amount
                async with db.execute("""
                    SELECT amount FROM payment_transactions 
                    WHERE tx_ref = ? AND user_id = ?
                """, (tx_ref, user_id)) as cursor:
                    row = await cursor.fetchone()
                    amount = row["amount"] if row else 0
    
                # ✅ Insert into donations table (if not already)
                await db.execute("""
                    INSERT OR IGNORE INTO donations (user_id, amount, tx_ref)
                    VALUES (?, ?, ?)
                """, (user_id, amount, tx_ref))
    
                # ✅ All donations now treated as philanthropic
                await db.execute("""
                    UPDATE donations
                    SET donation_type = 'philanthropic', simulated_referrals = 0
                    WHERE tx_ref = ?
                """, (tx_ref,))
    
                await db.commit()
    
            await update.message.reply_text(
                f"🎉 *Thank you for your donation of {amount:,} USDT!*\n\n"
                "Your contribution strengthens our community outreach and impact.",
                parse_mode=ParseMode.MARKDOWN
            )
    
        except Exception as e:
            logger.error(f"[verify_donation_payment] Error: {e}")
            await update.message.reply_text("✅ Donation received, but an error occurred logging it.")

    async def start_funding_intro(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id

        tier_row = await db_fetchone("SELECT tier FROM members WHERE user_id = ?", (user_id,))
        allowed_tiers = {"Tribe Master", "Backbone Legend"}

        if not tier_row or tier_row["tier"] not in allowed_tiers:
            await update.message.reply_text(
                "🚫 Only members from the *Tribe Master* tier upward can use this feature.",
                parse_mode=ParseMode.MARKDOWN
            )
            return

        context.user_data["awaiting_project_summary"] = True

        message = (
            "*🚀 MFB Project Support*\n\n"
            "You can execute impact projects and receive 5–100% refunds.\n\n"
            "✅ Ensure your project meets our criteria before submitting.\n"
            f"[📄 View Project Requirements]({PROJECT_REQUIREMENTS_URL})\n\n"
            "*Reply with your project name and a brief summary to continue.*"
        )
        await update.message.reply_text(
            message, parse_mode=ParseMode.MARKDOWN, disable_web_page_preview=True
        )

    async def handle_project_summary(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.user_data.get("awaiting_project_summary"):
            return

        context.user_data["project_summary"] = update.message.text
        context.user_data["awaiting_project_summary"] = False

        buttons = [
            [InlineKeyboardButton(f"{i} USDT", callback_data=f"project_cost_{i}")]
            for i in range(100, 200, 300, 400, 500, 600, 700, 800, 900, 1000)
        ]

        await update.message.reply_text(
            "💰 *Select your project cost (in USDT)*",
            reply_markup=InlineKeyboardMarkup(buttons),
            parse_mode=ParseMode.MARKDOWN
        )

    async def handle_project_cost_selection(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()

        try:
            cost = int(query.data.split("_")[-1])
        except ValueError:
            await query.edit_message_text("❌ Invalid project cost.")
            return

        user_id = query.from_user.id

        # ✅ Fetch ETC fee and given_count
        async with get_async_db_connection() as db:
            member = await db_fetchone("SELECT etc_fee FROM members WHERE user_id = ?", (user_id,))
            etc_fee = member["etc_fee"] if member else 0

            given_count_row = await db_fetchone(
                "SELECT COUNT(*) as total FROM help_agreements WHERE helper_id = ? AND status = 'confirmed'",
                (user_id,)
            )
            given_count = given_count_row["total"] if given_count_row else 0

        # ✅ Enforce max cap (ETC × given_count)
        max_allowed = etc_fee * (given_count or 1)
        if cost * 1500 > max_allowed:
            await query.edit_message_text(
                f"⚠️ Your project cap is {max_allowed:,} USDT based on your giving history.\n"
                f"Please select a lower amount."
            )
            return

        # ✅ Save cost and generate payment link
        context.user_data["project_cost"] = cost
        commitment_fee = int(cost * 0.10) # 10% of cost in USDT

        payment_link = await self.payment_processor.generate_payment_link(
            user_id=user_id,
            amount=commitment_fee,
            purpose="project_commitment",
            context=context
        )

        if not payment_link:
            await query.edit_message_text("❌ Could not generate payment link.")
            return

        await query.edit_message_text(
            f"💳 *Pay {commitment_fee:,} USDT (10% of {cost} USDT) to confirm your application.*",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("Pay Now", url=payment_link)],
                [InlineKeyboardButton("✅ I’ve Paid", callback_data="project_paid")]
            ]),
            parse_mode=ParseMode.MARKDOWN
        )

    async def handle_project_payment_confirmation(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        user_id = query.from_user.id

        tx_ref = await self._get_latest_project_tx_ref(user_id)
        if not tx_ref:
            await query.edit_message_text("❌ No recent commitment payment found.")
            return

        verified = await self.payment_processor.verify_payment(tx_ref)
        if not verified:
            await query.edit_message_text("❌ Payment not verified yet. Try again soon.")
            return

        context.user_data["awaiting_project_zip"] = True
        await query.edit_message_text(
            "📂 *Payment confirmed! Please upload your project report as a .zip file.*",
            parse_mode=ParseMode.MARKDOWN
        )

    async def handle_project_zip_upload(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not context.user_data.get("awaiting_project_zip"):
            return

        doc = update.message.document
        if not doc.file_name.endswith(".zip"):
            await update.message.reply_text("❌ Only .zip files are accepted.")
            return

        await context.bot.send_document(
            chat_id=SUPPORT_GROUP_ID,
            document=doc.file_id,
            caption=(
                f"🧾 *New Project Submission*\n"
                f"👤 User: `{update.effective_user.id}`\n"
                f"💬 Summary: {escape_markdown(context.user_data.get('project_summary', 'N/A'), version=2)}\n"
                f"💵 Cost: {context.user_data.get('project_cost')} USDT"
            ),
            parse_mode=ParseMode.MARKDOWN
        )

        context.user_data.clear()
        await update.message.reply_text(
            "✅ *Thank you!*\n\nYour report has been submitted. We'll review and get back to you shortly.",
            parse_mode=ParseMode.MARKDOWN
        )

    async def _get_latest_project_tx_ref(self, user_id):
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT tx_ref FROM payment_transactions
                WHERE user_id = ? AND purpose = 'project_commitment' AND status = 'pending'
                ORDER BY rowid DESC LIMIT 1
            """, (user_id,)) as cursor:
                row = await cursor.fetchone()
                return row["tx_ref"] if row else None

    async def approve_project_refund(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command: /approved @username 50"""
        if not context.args or len(context.args) < 2:
            await update.message.reply_text("Usage: /approved @username 50")
            return

        username_or_id = context.args[0].lstrip("@")
        percent_str = context.args[1].replace("%", "")

        try:
            approved_percent = int(percent_str)
            if approved_percent <= 0 or approved_percent > 100:
                raise ValueError
        except ValueError:
            await update.message.reply_text("❌ Invalid percentage value.")
            return

        try:
            user = await context.bot.get_chat(username_or_id)
            user_id = user.id
        except Exception:
            await update.message.reply_text("❌ Could not find user.")
            return

        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT project_cost FROM (
                    SELECT MAX(project_cost) as project_cost FROM project_funding
                    WHERE user_id = ?
                )
            """, (user_id,)) as cursor:
                row = await cursor.fetchone()
                if not row or not row["project_cost"]:
                    await update.message.reply_text("❌ No project cost found for this user.")
                    return
                cost = row["project_cost"]

            approved_usdt = int((approved_percent / 100) * cost)

            await db.execute("""
                INSERT INTO project_funding (user_id, project_usdt_cost, approved_percent, 
                approved_usdt_amount, remaining_usdt_to_pay, is_fully_paid)
                VALUES (?, ?, ?, ?, ?, 0)
            """, (user_id, cost, approved_percent, approved_usdt, approved_usdt))

            await db.execute("""
                INSERT INTO donation_deductions (reason, amount_usdt) 
                VALUES (?, ?)
            """, (f"Project refund for user {user_id}", approved_usdt))

            await db.commit()

        await update.message.reply_text(
            f"✅ Approved {approved_percent}% refund for project worth {cost} USDT.\n"
            f"{approved_usdt} USDT will be paid from future referrals."
        )

    async def list_projects(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """List approved or completed community projects"""

        async with get_async_db_connection() as db:
            async with db.execute(
                """
                SELECT project_name, summary
                FROM projects
                WHERE status IN ('approved', 'completed')
                ORDER BY submitted_at DESC
                LIMIT 10
                """
            ) as cursor:
                rows = await cursor.fetchall()

        if not rows:
            await update.message.reply_text(
                "📭 No approved projects have been published yet. Please check back soon."
            )
            return

        message = "*📌 Approved Community Projects*\n\n"
        for i, row in enumerate(rows, start=1):
            name = escape_markdown(row['project_name'], version=2)
            summary = escape_markdown(row['summary'], version=2)
            message += f"{i}. *{name}*\n_{summary}_\n\n"

        await update.message.reply_text(message, parse_mode=ParseMode.MARKDOWN)

    def register_donation_handlers(self, app):
        app.add_handlers([
            # Donation flow
            CommandHandler("donate", self.start_donation_intro),
            MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_donation_amount),
            CallbackQueryHandler(self.handle_donation_callback, pattern="^verify_donation$"),

            # Project funding flow
            CommandHandler("projects", self.start_funding_intro),
            CallbackQueryHandler(self.handle_project_cost_selection, pattern=r"^project_cost_\d+$"),
            CallbackQueryHandler(self.handle_project_payment_confirmation, pattern="^project_paid$"),
            MessageHandler(filters.Document.ZIP, self.handle_project_zip_upload),
            MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_project_summary),

            # Admin tools
            CommandHandler("approved", self.approve_project_refund),
            CommandHandler("listprojects", self.list_projects),
        ])
