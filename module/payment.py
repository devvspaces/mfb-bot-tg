# module/payment.py
# Standard library
import os
from datetime import datetime
from typing import Optional

# Third-party
import httpx
from telegram.ext import ContextTypes
from telegram import Update

# Intra-project
from core.config import logger
from core.db_utils import get_async_db_connection

# Config
FLW_SECRET_KEY = os.getenv("FLW_SECRET_KEY")
if not FLW_SECRET_KEY:
    raise ValueError("Missing Flutterwave secret key")
FLW_BASE_URL = os.getenv("FLW_BASE_URL", "https://api.flutterwave.com/v3")
if not FLW_BASE_URL:
    FLW_BASE_URL = "https://api.flutterwave.com/v3"  # Default as fallback

class PaymentProcessor:
    def __init__(self):
        """Initialize the PaymentProcessor with necessary configurations."""
        self.headers = {
            "Authorization": f"Bearer {FLW_SECRET_KEY}",
            "Content-Type": "application/json"
        }
        self.client = httpx.AsyncClient(base_url=FLW_BASE_URL, headers=self.headers)

    async def generate_payment_link(
        self,
        user_id: int,
        amount: float,
        purpose: str,
        context: ContextTypes.DEFAULT_TYPE
    ) -> Optional[str]:
        """Generate Flutterwave payment link for Telegram users"""
        tx_ref = f"MFB_{user_id}_{purpose}_{int(datetime.now().timestamp())}"
        
        payload = {
            "tx_ref": tx_ref,
            "amount": str(amount),
            "currency": "NGN",
            "payment_options": "card,account,ussd",
            "redirect_url": f"https://t.me/{context.bot.username}?start=verify_{tx_ref}",
            "customer": {
                "email": f"{user_id}@mfb.telegram",  # Dummy email
                "phonenumber": "",  # Not required
                "name": str(user_id)  # Will be overridden by Telegram data
            },
            "customizations": {
                "title": "MFB Payment",
                "description": f"{purpose.replace('_', ' ').title()}",
                "logo": ""  # Optional logo URL
            }
        }

        try:
            response = await self.client.post("/payments", json=payload)
            response.raise_for_status()
            return response.json().get("data", {}).get("link")
        except Exception as e:
            logger.error(f"Payment link generation failed: {e}")
            return None

    async def verify_payment(self, tx_ref: str) -> bool:
        """Verify transaction status"""
        try:
            response = await self.client.get(f"/transactions/verify_by_reference?tx_ref={tx_ref}")
            data = response.json().get("data", {})
            return data.get("status") == "successful" and float(data.get("amount")) > 0
        except Exception as e:
            logger.error(f"Payment verification failed: {e}")
            return False
        
    async def verify_payment(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Deep link entry to verify payments by tx_ref"""
        try:
            if not context.args or not context.args[0].startswith('verify_'):
                await update.message.reply_text("❌ Invalid verification format.")
                return
    
            tx_ref = context.args[0].replace('verify_', '')
            parts = tx_ref.split("_")
    
            if len(parts) < 4 or parts[0] != "MFB":
                await update.message.reply_text("❌ Invalid transaction reference.")
                return
    
            user_id = int(parts[1])
            purpose = parts[2]
    
            # ✅ Verify via Flutterwave
            is_verified = await self.payment.verify_payment(tx_ref)
    
            if not is_verified:
                await update.message.reply_text("❌ Payment not verified yet. Please wait and try again.")
                return
    
            # ✅ Save to payment_transactions (if not already saved)
            async with get_async_db_connection() as db:
                async with db.execute("SELECT 1 FROM payment_transactions WHERE tx_ref = ?", (tx_ref,)) as cursor:
                    exists = await cursor.fetchone()
    
                if not exists:
                    await db.execute("""
                        INSERT INTO payment_transactions (
                            tx_ref, user_id, amount, purpose, status, verified_at, raw_response
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        tx_ref, user_id, 0, purpose, "completed", datetime.now(), "verified"
                    ))
                    await db.commit()
    
            # ✅ Route to appropriate post-verification flow
            if purpose == "etc_fee":
                await self.subscription.handle_subscription_payment(update, context)
            elif purpose == "upgrade":
                await self.upgrade.handle_upgrade_payment(update, context)
            elif purpose == "renewal":
                await self.renewal.handle_renewal_payment(update, context)
            elif purpose == "donation":
                await self.donation.verify_donation_payment(update, context, tx_ref)
            else:
                await update.message.reply_text("✅ Payment verified, but purpose is unrecognized.")
                logger.warning(f"[verify_payment] Unhandled purpose: {purpose} in tx_ref: {tx_ref}")
    
        except Exception as e:
            logger.error(f"[verify_payment] Failed: {e}", exc_info=True)
            await update.message.reply_text("❌ An unexpected error occurred during verification.")