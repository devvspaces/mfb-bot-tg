# financial_health.py
# Standard library
from datetime import datetime
from typing import Dict, Optional

# Third-party
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
)

# Intra-project
from core.db_utils import get_async_db_connection, db_fetchone
from core.constants import COUNTRY_CURRENCY_SYMBOLS
from module.referral import ReferralSystem

class FinancialHealth:
    def __init__(self, db_name: str, bot=None, initial_data: Optional[Dict[str, float]] = None):
        """Handle financial health with bot and database access"""
        self.db_name = db_name
        self.data = initial_data or {}
        self.referral_system = ReferralSystem(bot=bot)  # Pass bot explicitly

        # Initialize with default values
        self.income = self.data.get("monthly_income", 0)
        self.expenses = self.data.get("monthly_expenses", 0)
        self.assets_value = self.data.get("assets_value", 0)
        self.savings = self.data.get("savings", 0)
        self.liquid_cash = self.data.get("liquid_cash", 0)
        self.asset_income = self.data.get("assets_income", 0)
        self.no_interest_debt = self.data.get("no_interest_debt", 0)
        self.interest_debt = self.data.get("interest_debt_amount", 0)
        self.interest_rate = self.data.get("interest_rate", 0)

    def get_currency_symbol_from_country_name(self, country_name: str) -> str:
        """Returns currency symbol for the given country name. Defaults to $ if not found."""
        symbol = COUNTRY_CURRENCY_SYMBOLS.get(country_name.strip().title(), "$")
        if isinstance(symbol, tuple):
            return symbol[0]
        return symbol
    
    async def get_user_country(self, user_id: int) -> str:
        async with get_async_db_connection() as db:
            result = await db_fetchone("SELECT country FROM members WHERE user_id = ?", (user_id,))
            return result["country"] if result and result["country"] else "Nigeria"

    async def generate_dashboard(self, user_id: int) -> str:
        country = await self.get_user_country(user_id)
        currency_symbol = self.get_currency_symbol_from_country_name(country)
        
        # Calculations (now using dict keys directly)
        total_assets = self.data.get("assets_value", 0) + self.data.get("savings", 0) + self.data.get("liquid_cash", 0)
        total_debt = self.data.get("no_interest_debt", 0) + self.data.get("interest_debt_amount", 0)
        net_worth = total_assets - total_debt
    
        # Color logic (unchanged)
        if net_worth < 0:
            color = "🔴"
        elif net_worth < total_assets:
            color = "🟠"
        else:
            color = "🟢"
    
        # Flow calculations
        income = self.data.get("monthly_income", 0)
        expenses = self.data.get("monthly_expenses", 0)
        asset_income = self.data.get("assets_income", 0)
        interest_debt = self.data.get("interest_debt_amount", 0)
        interest_rate = self.data.get("interest_rate", 0)
    
        passive_monthly_income = asset_income / 12
        net_flow = (income + passive_monthly_income) - expenses
        monthly_interest = (interest_debt * interest_rate / 100) / 12 if interest_debt else 0
    
        # Targets (unchanged logic, updated variable references)
        freedom_target = (expenses * 12) / 0.12 if expenses else 0
        emergency_target = expenses * 12
    
        # Missions (updated references)
        debt_alloc = min(income * 0.3, total_debt)
        months_to_clear = int(total_debt / debt_alloc) if debt_alloc else 0
    
        invest_alloc = min(income * 0.1, freedom_target / 72) if freedom_target else 0
        invest_months = int(freedom_target / invest_alloc) if invest_alloc else 0
    
        save_alloc = min(income * 0.1, emergency_target / 24) if emergency_target else 0
        save_months = int(emergency_target / save_alloc) if save_alloc else 0
        save_week = round(save_alloc / 4.33)
        save_day = round(save_alloc / 30)
    
        # Referral logic (updated references)
        income_gap = max(0, expenses * 2 - income)
        referral_pay = 5000
        weekly_referrals = round((income_gap / referral_pay) / 4) if income_gap else 0
    
        now = datetime.now().strftime("%B %d, %Y")

        return f"""
👋 *Welcome to Your Financial Health Dashboard!*

Last updated: {now}  
Currency: {currency_symbol} ({country})

──────────────────────
💰 *Your Net Worth*: {color} {currency_symbol}{net_worth:,.0f}  
= Total Assets ({currency_symbol}{total_assets:,.0f}) - Total Debt ({currency_symbol}{total_debt:,.0f})

• Assets Breakdown:  
    - Assets: {currency_symbol}{self.assets_value:,.0f}  
    - Savings: {currency_symbol}{self.savings:,.0f}  
    - Liquid Cash: {currency_symbol}{self.liquid_cash:,.0f}  

• Debt Breakdown:  
    - Interest Debt: {currency_symbol}{self.interest_debt:,.0f} @ {self.interest_rate:.0f}%  
    - No-Interest Debt: {currency_symbol}{self.no_interest_debt:,.0f}  
    - Monthly Interest Accrual: {currency_symbol}{monthly_interest:,.0f}  

• Monthly Flow Snapshot (for context):  
    - Income: {currency_symbol}{self.income:,.0f}  
    - Asset Income: {currency_symbol}{passive_monthly_income:,.0f}  
    - Expenses: {currency_symbol}{self.expenses:,.0f}  
    → *Net Flow: {currency_symbol}{net_flow:,.0f}/month*

──────────────────────
🎯 *Your Financial Goals*

1. 🔓 Zero Debt → {"✅" if total_debt == 0 else "❌"}  
• Total Debt: {currency_symbol}{total_debt:,.0f} → Must reduce to {currency_symbol}0  

2. 📈 Income ≥ 2x Expenses → {"✅" if self.income >= 2 * self.expenses else "❌"}  
• Income: {currency_symbol}{self.income:,.0f} | Expenses: {currency_symbol}{self.expenses:,.0f}  
• Deficit: {currency_symbol}{income_gap:,.0f}  

3. 🏝️ Freedom Fund → {"✅" if 0 < self.savings >= freedom_target else "❌"}  
• You need: {currency_symbol}{freedom_target:,.0f}  
• Why? At least 12% annual returns from {currency_symbol}{freedom_target:,.0f} = {currency_symbol}{self.expenses * 12:,.0f}/year = {currency_symbol}{self.expenses:,.0f}/month  
• Formula: {currency_symbol}{self.expenses:,.0f} × 12 ÷ 0.12  

4. 🆘 Emergency Fund → {"✅" if self.savings >= emergency_target else "❌"}  
• Target: {currency_symbol}{emergency_target:,.0f} (12 months of expenses)  
• Current Savings: {currency_symbol}{self.savings:,.0f}  
• Deficit: {currency_symbol}{emergency_target - self.savings:,.0f}  

5. ⚖️ Expenses ≤ 50% of Income → {"✅" if self.expenses <= 0.5 * self.income else "❌"}  
• Income: {currency_symbol}{self.income:,.0f} | Expenses: {currency_symbol}{self.expenses:,.0f}  
• Target: Max {currency_symbol}{self.income * 0.5:,.0f}/month

──────────────────────
🧭 *Your Current Mission*

a. 💣 *Clear Debt*  
• Suggest: Sell 20% of assets → {currency_symbol}{self.assets_value * 0.2:,.0f}  
• Or allocate {currency_symbol}{debt_alloc:,.0f}/month over {months_to_clear} months  
• Reminder: Interest debt is adding {currency_symbol}{monthly_interest:,.0f} monthly

b. 📈 *Increase Income*  
• Target: Add {currency_symbol}{income_gap:,.0f}/month  
• Tip:  
  - Start with {weekly_referrals} MFB referrals/week  
  - Convert existing assets to cash generators (e.g. car, freezer)

c. ✂️ *Reduce Monthly Expenses*  
• Try trimming {currency_symbol}{self.expenses * 0.2:,.0f}/month (20%)  
• New Target: {currency_symbol}{self.expenses * 0.8:,.0f}/month  

d. 🏗️ *Build Your Freedom Fund*  
• Invest {currency_symbol}{invest_alloc:,.0f}/month for ~{invest_months} months  
• Target: {currency_symbol}{freedom_target:,.0f} in assets at 12% annual returns

e. 🚨 *Build Emergency Fund*  
• Save {currency_symbol}{save_alloc:,.0f}/month for {save_months} months  
• Or {currency_symbol}{save_week:,.0f}/week  
• Or {currency_symbol}{save_day:,.0f}/day

──────────────────────
📅 *30-Day Financial Habits*

✅ 1. Track daily expenses (offline/logbook)  
✅ 2. No new debt for 30 days  
✅ 3. Refer {weekly_referrals} people/week to MFB  
✅ 4. Review 1 expense each week to trim 5–10%  
✅ 5. Save {currency_symbol}{save_day:,.0f} daily toward emergency fund

──────────────────────
💡 *Remember This...*

As your income increases — especially passive income generating from your assets — and as you stick to the mission of consistently:

• Saving 10%  
• Investing 10%  
• Clearing debt with 30%  
• Keeping expenses below 50%

...you’ll reach your financial goals faster and watch your net worth grow stronger. Stay consistent. One step at a time.

──────────────────────
Need to update anything?  
Use:
• `/update_finance monthly_income <amount>`  
• `/update_finance monthly_expenses <amount>`  
• `/update_finance savings <amount>`  
• `/update_finance liquid_cash <amount>`  
• `/update_finance assets_value <amount>`  
• `/update_finance no_interest_debt <amount>`  
• `/update_finance interest_debt_amount <rate> <amount>`  
• `/update_finance assets_income <amount>`
""".strip()

    # --- Dashboard Handler ---
    async def _generate_from_user_data(self, user_id: int, user_data: Dict[str, float]) -> str:
        """Creates a temporary instance to use your original generate_dashboard()"""
        temp_instance = FinancialHealth(
            db_name=self.db_name,
            initial_data=user_data  # Loads data into self.data
        )
        return await temp_instance.generate_dashboard(user_id)
    
    async def assign_verifiers_if_needed(self, user_id: int, db) -> None:
        # Check if user already has 2 verifiers assigned
        async with db.execute("""
            SELECT COUNT(*) FROM verification_assignments 
            WHERE user_id = ?
        """, (user_id,)) as cursor:
            count = (await cursor.fetchone())[0]
        
        if count < 2:
            # Assign 2 random verifiers
            async with db.execute("""
                SELECT user_id FROM members 
                WHERE user_id != ? AND user_id NOT IN (
                    SELECT assigned_user_id FROM verification_assignments 
                    WHERE user_id = ?
                ) ORDER BY RANDOM() LIMIT 2
            """, (user_id, user_id)) as cursor:
                for (assigned_id,) in await cursor.fetchall():
                    await db.execute("""
                        INSERT OR IGNORE INTO verification_assignments 
                        (user_id, assigned_user_id) VALUES (?, ?)
                    """, (user_id, assigned_id))
        
        # Check if user is being verified by at least 2 others
        async with db.execute("""
            SELECT COUNT(*) FROM verification_assignments 
            WHERE assigned_user_id = ?
        """, (user_id,)) as cursor:
            assigned_count = (await cursor.fetchone())[0]
        
        if assigned_count < 2:
            async with db.execute("""
                SELECT user_id FROM members 
                WHERE user_id != ? AND user_id NOT IN (
                    SELECT user_id FROM verification_assignments 
                    WHERE assigned_user_id = ?
                ) ORDER BY RANDOM() LIMIT 2
            """, (user_id, user_id)) as cursor:
                for (assigner_id,) in await cursor.fetchall():
                    await db.execute("""
                        INSERT OR IGNORE INTO verification_assignments 
                        (user_id, assigned_user_id) VALUES (?, ?)
                    """, (assigner_id, user_id))
        
        await db.commit()
        
    async def handle_verification_button(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        verifier_id = query.from_user.id
        target_id = int(query.data.split("_")[1])  # Now just verify_12345
        
        async with get_async_db_connection() as db:
            # Check if already verified
            async with db.execute("""
                SELECT verified FROM verification_assignments 
                WHERE user_id = ? AND assigned_user_id = ?
            """, (verifier_id, target_id)) as cursor:
                row = await cursor.fetchone()
            
            if row and row[0] == 1:
                await query.answer("Already verified!", show_alert=True)
                return
            
            # Mark as verified
            await db.execute("""
                UPDATE verification_assignments
                SET verified = 1, verified_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND assigned_user_id = ?
            """, (verifier_id, target_id))
            
            # Reward verifier (first verification only)
            async with db.execute("""
                SELECT COUNT(*) FROM verification_assignments
                WHERE user_id = ? AND verified = 1
            """, (verifier_id,)) as cursor:
                if (await cursor.fetchone())[0] == 1:
                    await self.referral_system.update_bonus(verifier_id, 'verify_any')
            
            # Reward target (first verification only)
            async with db.execute("""
                SELECT COUNT(*) FROM verification_assignments
                WHERE assigned_user_id = ? AND verified = 1
            """, (target_id,)) as cursor:
                if (await cursor.fetchone())[0] == 1:
                    await self.referral_system.update_bonus(target_id, 'verify_any')
            
            await db.commit()
        
        await query.edit_message_text("✅ Verification recorded successfully!")
        
    async def financial_health(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        
        # Step 1: Fetch data (priority: database > context.user_data)
        async with get_async_db_connection() as db:
            db_data = await self._get_user_financial_data(db, user_id)
        
        user_data = db_data if db_data else context.user_data
    
        # Step 2: Handle missing data (original logic)
        if not user_data:
            await update.message.reply_text(
                "❗ Enter your financial details using /update_finance or the individual commands."
            )
            async with get_async_db_connection() as db:
                await self.assign_verifiers_if_needed(user_id, db)
            return
    
        # Step 3: Check for missing fields (original required_fields)
        required_fields = [
            "monthly_income", 
            "monthly_expenses", 
            "assets_value",
            "savings", 
            "liquid_cash", 
            "no_interest_debt",
            "interest_debt_amount", 
            "interest_rate", 
            "assets_income"
        ]
        missing = [field for field in required_fields if field not in user_data]
        
        if missing:
            formatted = "\n".join(f"• /update_finance {field} <amount>" for field in missing)
            await update.message.reply_text(f"❗ Missing fields:\n\n{formatted}")
            return
    
        # Step 4: Generate dashboard
        dashboard = (
            await self.generate_dashboard(user_id)  # Uses instance data (for DB-loaded values)
            if db_data
            else await self._generate_from_user_data(user_id, user_data)  # For context.user_data
        )

        # Step 5: Add "Save" button for temporary data
        reply_markup = None
        if not db_data and context.user_data:
            reply_markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("💾 Save to Database", callback_data="save_financial_data")]
            ])

        # Step 6: Send dashboard (original message handling)
        await update.message.reply_markdown_v2(
            dashboard[:4096],
            reply_markup=reply_markup
        )
    
        # Step 7: Original bonus logic
        await self.referral_system.update_bonus(user_id, 'financial_health')
    
        # Step 8: Original verification logic
        async with get_async_db_connection() as db:
            await self.assign_verifiers_if_needed(user_id, db)
            
    async def _get_user_financial_data(self, db, user_id: int) -> Optional[Dict[str, float]]:
        """Fetch saved financial data from database with ALL original fields."""
        async with db.execute("""
            SELECT 
                monthly_income, monthly_expenses, assets_value,
                savings, liquid_cash, no_interest_debt,
                interest_debt_amount, interest_rate, assets_income
            FROM user_finances 
            WHERE user_id = ?
        """, (user_id,)) as cursor:
            row = await cursor.fetchone()
            
        if not row:
            return None
            
        # Map to original field names (including interest_debt_amount)
        return {
            "monthly_income": row[0],
            "monthly_expenses": row[1],
            "assets_value": row[2],
            "savings": row[3],
            "liquid_cash": row[4],
            "no_interest_debt": row[5],
            "interest_debt_amount": row[6],  # Original field name
            "interest_rate": row[7],
            "assets_income": row[8]
        }

    # --- Input Updaters ---
    async def update_finance(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Update a single financial field using context.user_data."""
        user_id = update.effective_user.id
        country = await self.get_user_country(user_id)
        currency_symbol = self.get_currency_symbol_from_country_name(country)
        args = context.args
    
        # Validate input format: /update_finance <field> <value>
        if len(args) < 2:
            await update.message.reply_text(
                "❌ Format: /update_finance <field> <value>\n"
                "Example: /update_finance monthly_income 500000"
            )
            return
    
        field = args[0].lower()  # Normalize key (e.g., "Monthly_Income" → "monthly_income")
        valid_fields = {
            "monthly_income", "monthly_expenses", "assets_value", 
            "savings", "liquid_cash", "no_interest_debt", 
            "interest_debt_amount", "interest_rate", "assets_income"
        }
    
        # Validate field
        if field not in valid_fields:
            await update.message.reply_text(
                f"❌ Invalid field. Allowed fields: {', '.join(valid_fields)}"
            )
            return
    
        # Special handling for interest_debt (requires rate + amount)
        if field == "interest_debt_amount":
            if len(args) < 3:
                await update.message.reply_text(
                    "❌ For interest debt, use: /update_finance interest_debt_amount <rate> <amount>"
                )
                return
            try:
                rate = float(args[1])
                amount = float(args[2])
                context.user_data["interest_rate"] = rate
                context.user_data["interest_debt_amount"] = amount
                await update.message.reply_text(
                    f"✅ Interest Debt updated to {currency_symbol}{amount:,.0f} at {rate:.1f}% annual rate."
                )
            except ValueError:
                await update.message.reply_text("❌ Interest rate and amount must be numbers.")
            return

        # Handle other fields
        try:
            value = float(args[1])
            context.user_data[field] = value
            await update.message.reply_text(
                f"✅ {field.replace('_', ' ').title()} updated to {currency_symbol}{value:,.0f}."
            )
        except ValueError:
            await update.message.reply_text("❌ Value must be a number.")
            
            async def _save_user_financial_data(self, db, user_id: int, data: Dict[str, float]) -> None:
                """Save/update financial data in database."""
                await db.execute("""
                    INSERT OR REPLACE INTO user_finances (
                        user_id, monthly_income, monthly_expenses, assets_value,
                        savings, liquid_cash, no_interest_debt, interest_debt_amount,
                        interest_rate, assets_income
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    user_id,
                    data.get("monthly_income", 0),
                    data.get("monthly_expenses", 0),
                    data.get("assets_value", 0),
                    data.get("savings", 0),
                    data.get("liquid_cash", 0),
                    data.get("no_interest_debt", 0),
                    data.get("interest_debt_amount", 0),
                    data.get("interest_rate", 0),
                    data.get("assets_income", 0)
                ))
                await db.commit()
        
    async def handle_save_financial_data(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        user_id = query.from_user.id
    
        if not context.user_data:
            await query.answer("No data to save!", show_alert=True)
            return
    
        async with get_async_db_connection() as db:
            await self._save_user_financial_data(db, user_id, context.user_data)
        
        await query.answer("✅ Data saved to database!")
        await query.edit_message_reply_markup(reply_markup=None)  # Remove the button
    
    async def get_verification_dashboard(self, user_id: int) -> str:
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT assigned_user_id, type, verified FROM verification_assignments
                WHERE user_id = ?
            """, (user_id,)) as cursor:
                to_verify = await cursor.fetchall()
    
            async with db.execute("""
                SELECT user_id, type, verified FROM verification_assignments
                WHERE assigned_user_id = ?
            """, (user_id,)) as cursor:
                my_verifiers = await cursor.fetchall()
    
            async def get_username(uid: int) -> str:
                async with db.execute("SELECT username FROM members WHERE user_id = ?", (uid,)) as cur:
                    row = await cur.fetchone()
                    return row[0] if row and row[0] else f"User {uid}"
    
        text = "🔍 *Verification Dashboard*\n\n"
    
        text += "👥 *You’ve Been Assigned To Verify:*\n"
        if not to_verify:
            text += "– No one assigned yet.\n"
        else:
            for uid, t, v in to_verify:
                username = await get_username(uid)
                status = "✅ Verified" if v else "⏳ Pending"
                text += f"• {username} – {status}\n"
    
        text += "\n🔒 *Your Assigned Verifiers:*\n"
        if not my_verifiers:
            text += "– No verifiers yet.\n"
        else:
            for vid, t, v in my_verifiers:
                username = await get_username(vid)
                status = "✅ Done" if v else "⏳ Waiting"
                text += f"• By {username} – {status}\n"
    
        return text
    
    # --- Registration Function ---
    def register_financial_handlers(self, app):
        app.add_handler(CommandHandler("update_finance", self.update_finance))
        app.add_handler(CommandHandler("financial_health", self.financial_health))
        app.add_handler(CallbackQueryHandler(
            self.handle_verification_button,
            pattern=r"^verify_\d+$"  # Now just /verify_123 without type
        ))
        app.add_handler(CallbackQueryHandler(
            self.handle_save_financial_data,
            pattern=r"^save_financial_data$"
        ))
