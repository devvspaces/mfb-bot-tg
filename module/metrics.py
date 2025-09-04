# module/metrics.py
# Standard library
import csv
import io
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

# Third-party
import aiosqlite
from telegram import Update
from telegram.ext import (
    CommandHandler,
    Application,
    ContextTypes,
)

# Intra-project
from core.config import ADMIN_IDS, logger
from core.db_utils import get_async_db_connection

class MetricsTracker:
    def __init__(self, db_name: str):
        self.db_name = db_name

    async def is_bot_admin(self, user_id: int) -> bool:
        return user_id in ADMIN_IDS

    async def record_milestone(self, user_id: int, milestone_name: str):
        query = """
            INSERT INTO milestone_achievements (user_id, milestone_name, achievement_date)
            VALUES (?, ?, datetime('now', 'localtime'))
        """
        async with get_async_db_connection() as db:
            await db.execute(query, (user_id, milestone_name))
            await db.commit()

    async def record_command_usage(self, user_id: int, command: str, response_time: float):
        query = """
            INSERT INTO command_metrics (user_id, command_name, response_time, timestamp)
            VALUES (?, ?, ?, datetime('now'))
        """
        async with get_async_db_connection() as db:
            await db.execute(query, (user_id, command, response_time))
            await db.commit()

    async def record_test_attempt(self, user_id: int, score: int, passed: bool):
        """Record test attempt with detailed results and update metrics"""
        query = """
            INSERT INTO test_attempts (
                user_id, attempt_date, score, passed, retake_eligible_date
            ) VALUES (?, datetime('now'), ?, ?, datetime('now', '+7 days'))
        """
        async with get_async_db_connection() as db:
            await db.execute(query, (user_id, score, passed))
            await db.commit()

    async def get_user_test_stats(self, user_id: int) -> dict:
        query = """
            SELECT 
                COUNT(*) as total_attempts,
                MAX(score) as best_score,
                MIN(score) as worst_score,
                AVG(score) as average_score,
                SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END) as passed_count,
                MIN(CASE WHEN passed = 1 THEN attempt_date ELSE NULL END) as first_pass_date,
                MAX(retake_eligible_date) as next_eligible_date
            FROM test_attempts
            WHERE user_id = ?
        """
        async with get_async_db_connection() as db:
            async with db.execute(query, (user_id,)) as cursor:
                row = await cursor.fetchone()
        return dict(row) if row else {}

    async def get_total_bot_users(self) -> int:
        async with get_async_db_connection() as db:
            row = await db.execute("SELECT COUNT(DISTINCT user_id) FROM user_interactions")
            return (await row.fetchone())[0]

    async def get_total_members(self, country: Optional[str] = None) -> int:
        async with get_async_db_connection() as db:
            if country:
                row = await db.execute(
                    "SELECT COUNT(*) FROM members WHERE country = ?", (country,)
                )
            else:
                row = await db.execute("SELECT COUNT(*) FROM members")
            return (await row.fetchone())[0]

    async def get_tier_counts(self, country: Optional[str] = None) -> Dict[str, int]:
        tiers = ['circle_builder', 'bridge_builder', 'clan_creator', 'tribe_master', 'backbone_legend']
        result = {}
        async with get_async_db_connection() as db:
            for tier in tiers:
                if country:
                    row = await db.execute(
                        "SELECT COUNT(*) FROM members WHERE tier = ? AND country = ?",
                        (tier, country)
                    )
                else:
                    row = await db.execute(
                        "SELECT COUNT(*) FROM members WHERE tier = ?", (tier,)
                    )
                result[tier] = (await row.fetchone())[0]
        return result

    async def get_certified_members(self) -> int:
        async with get_async_db_connection() as db:
            row = await db.execute("SELECT COUNT(*) FROM members WHERE is_certified = 1")
            return (await row.fetchone())[0]

    async def get_total_donations(self) -> float:
        async with get_async_db_connection() as db:
            row = await db.execute("SELECT SUM(amount) FROM donations")
            return (await row.fetchone())[0] or 0.0

    async def get_total_etc_fees(self) -> int:
        async with get_async_db_connection() as db:
            row = await db.execute("SELECT SUM(etc_fee) FROM members")
            return (await row.fetchone())[0] or 0

    async def get_total_help_sent(self) -> int:
        async with get_async_db_connection() as db:
            row = await db.execute("SELECT COUNT(*) FROM help_agreements WHERE status = 'confirmed'")
            return (await row.fetchone())[0]

    async def get_total_upgrades(self) -> int:
        async with get_async_db_connection() as db:
            row = await db.execute("SELECT COUNT(*) FROM tier_upgrades")
            return (await row.fetchone())[0]

    async def get_total_tests_taken(self) -> int:
        async with get_async_db_connection() as db:
            row = await db.execute("SELECT COUNT(*) FROM test_attempts")
            return (await row.fetchone())[0]

    async def get_total_matches(self) -> Dict[str, int]:
        async with get_async_db_connection() as db:
            sell = await db.execute("SELECT COUNT(*) FROM match_requests WHERE type = 'sell'")
            buy = await db.execute("SELECT COUNT(*) FROM match_requests WHERE type = 'buy'")
            total = await db.execute("SELECT COUNT(*) FROM match_requests")
            return {
                'match_sell': (await sell.fetchone())[0],
                'match_buy': (await buy.fetchone())[0],
                'match_total': (await total.fetchone())[0]
            }

    async def get_total_renewals(self) -> int:
        async with get_async_db_connection() as db:
            row = await db.execute(
                "SELECT COUNT(*) FROM renewal_submissions WHERE status = 'approved'"
            )
            return (await row.fetchone())[0] or 0

    async def get_max_possible_etc_fee(self) -> int:
        async with get_async_db_connection() as db:
            row = await db.execute(
                "SELECT SUM(new_fee) FROM renewal_submissions WHERE status = 'approved'"
            )
            return (await row.fetchone())[0] or 0

    async def get_etc_fee_gap(self) -> int:
        max_fee = await self.get_max_possible_etc_fee()
        total_fee = await self.get_total_etc_fees()
        return max((max_fee or 0) - (total_fee or 0), 0)
    
    async def get_members_by_country(self) -> dict:
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT country, COUNT(*) FROM members GROUP BY country
            """) as cursor:
                return {row[0]: row[1] for row in await cursor.fetchall() if row[0]}

    async def get_active_members(self, country: Optional[str] = None) -> int:
        async with get_async_db_connection() as db:
            if country:
                row = await db.execute(
                    "SELECT COUNT(*) FROM members WHERE last_active >= datetime('now', '-1 day') AND country = ?",
                    (country,)
                )
            else:
                row = await db.execute(
                    "SELECT COUNT(*) FROM members WHERE last_active >= datetime('now', '-1 day')"
                )
            return (await row.fetchone())[0]
    
    async def get_certified_by_country(self) -> dict:
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT country, COUNT(*) FROM members WHERE is_certified = 1 GROUP BY country
            """) as cursor:
                return {row[0]: row[1] for row in await cursor.fetchall() if row[0]}

    async def get_etc_fee_by_country(self) -> dict:
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT country, SUM(etc_fee) FROM members GROUP BY country
            """) as cursor:
                return {row[0]: row[1] or 0 for row in await cursor.fetchall() if row[0]}

    async def get_donations_by_country(self) -> dict:
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT m.country, SUM(d.amount)
                FROM donations d
                JOIN members m ON d.user_id = m.user_id
                GROUP BY m.country
            """) as cursor:
                return {row[0]: row[1] or 0 for row in await cursor.fetchall() if row[0]}

    async def get_test_attempts_by_country(self) -> dict:
        async with get_async_db_connection() as db:
            async with db.execute("""
                SELECT m.country, COUNT(*)
                FROM test_attempts t
                JOIN members m ON t.user_id = m.user_id
                GROUP BY m.country
            """) as cursor:
                return {row[0]: row[1] for row in await cursor.fetchall() if row[0]}

    async def build_summary(self) -> Dict[str, Any]:
        return {
            # Core stats
            'total_bot_users': await self.get_total_bot_users(),
            'total_members': await self.get_total_members(),
            'members_by_country': await self.get_members_by_country(),
            'certified_members': await self.get_certified_members(),
            'certified_by_country': await self.get_certified_by_country(),

            # Tier distribution
            'tier_counts': await self.get_tier_counts(),

            # Donations
            'total_donations': await self.get_total_donations(),
            'donations_by_country': await self.get_donations_by_country(),

            # ETC Fees
            'total_etc_fees': await self.get_total_etc_fees(),
            'etc_fees_by_country': await self.get_etc_fee_by_country(),
            'max_possible_etc_fee': await self.get_max_possible_etc_fee(),
            'etc_fee_gap': await self.get_etc_fee_gap(),

            # Help and upgrades
            'total_help_sent': await self.get_total_help_sent(),
            'total_renewals': await self.get_total_renewals(),
            'total_upgrades': await self.get_total_upgrades(),

            # Tests
            'total_tests_taken': await self.get_total_tests_taken(),
            'test_attempts_by_country': await self.get_test_attempts_by_country(),

            # Matching
            'match_counts': await self.get_total_matches(),
        }

    async def metrics_summary_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id
        if user_id not in ADMIN_IDS:
            await update.message.reply_text("❌ You are not authorized to use this command.")
            return

        await update.message.reply_text("⏳ Fetching current system metrics...")

        try:
            summary = await self.build_summary()

            def fmt_key(key: str) -> str:
                return key.replace('_', ' ').title()

            # Build response string (short format)
            message_lines = ["📊 *MFB Metrics Summary*\n"]
            for k, v in summary.items():
                if isinstance(v, dict):
                    if not v:
                        continue
                    message_lines.append(f"\n*{fmt_key(k)}*:")
                    for sub_k, sub_v in v.items():
                        message_lines.append(f"  • `{sub_k}`: {sub_v}")
                else:
                    message_lines.append(f"*{fmt_key(k)}*: `{v}`")

            await update.message.reply_text(
                "\n".join(message_lines),
                parse_mode="Markdown"
            )

        except Exception as e:
            await update.message.reply_text("❌ Failed to fetch metrics.")
            logger.exception("Error generating metrics summary")

    async def update_community_metrics(self):
        today = datetime.utcnow().strftime("%Y-%m-%d")
        async with get_async_db_connection() as db:
            async with db.execute("SELECT DISTINCT country FROM members WHERE country IS NOT NULL") as cursor:
                countries = [row[0] for row in await cursor.fetchall()]

            for country in countries:
                total_members = await self.get_total_members(country)
                active_members = await self.get_active_members(country)
                tier_counts = await self.get_tier_counts(country)
                await db.execute("""
                    INSERT OR REPLACE INTO community_metrics (
                        metric_date, country, total_members, active_members,
                        circle_builders, bridge_builders, clan_creators,
                        tribe_masters, backbone_legends, lessons_completed_total
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    today, country, total_members, active_members,
                    tier_counts['circle_builder'], tier_counts['bridge_builder'],
                    tier_counts['clan_creator'], tier_counts['tribe_master'],
                    tier_counts['backbone_legend']
                ))

            await db.commit()

    def register_metrics_handlers(self, app: Application):
        app.add_handler(CommandHandler("metrics", self.metrics_summary_command))
