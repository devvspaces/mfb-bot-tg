import csv
import io
from datetime import datetime, timedelta

import aiosqlite
from telegram import Update
from telegram.ext import ContextTypes, CommandHandler, Application

from core.db_utils import get_async_db_connection, db_fetchall
from core.tg_utils import is_bot_admin
from core.config import ADMIN_IDS, logger


class ExportData:

    async def export_test_metrics(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Export certification test metrics for admins"""
        if not await is_bot_admin(update.effective_user.id):
            await update.message.reply_text("❌ Admin access required")
            return

        try:
            async with get_async_db_connection() as db:
                async with db.execute("""
                    SELECT 
                        m.user_id,
                        m.username,
                        COUNT(r.id) AS attempts,
                        MAX(r.score) AS best_score,
                        MIN(r.score) AS worst_score,
                        ROUND(AVG(r.score), 2) AS avg_score,
                        SUM(CASE WHEN r.certified = 1 THEN 1 ELSE 0 END) AS passes,
                        MAX(r.test_date) AS last_attempt
                    FROM members m
                    LEFT JOIN test_results r ON m.user_id = r.user_id
                    GROUP BY m.user_id
                    HAVING attempts > 0
                    ORDER BY best_score DESC
                """) as cursor:
                    user_rows = await cursor.fetchall()

            csv_buffer = io.StringIO()
            writer = csv.writer(csv_buffer)
            writer.writerow([
                "User ID", "Username", "Attempts",
                "Best Score", "Worst Score", "Average Score",
                "Passes", "Last Attempt"
            ])
            writer.writerows(user_rows)
            csv_buffer.seek(0)

            await update.message.reply_document(
                document=io.BytesIO(csv_buffer.getvalue().encode()),
                filename="certification_test_metrics.csv",
                caption="📊 Certification Test Metrics"
            )

        except Exception as e:
            logger.error(f"Error exporting test metrics: {e}", exc_info=True)
            await update.message.reply_text("❌ Failed to export test metrics")

    async def export_members(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if update.effective_chat.type != "private":
            await update.message.reply_text("❗ Please use this command in DM with me for privacy and security.")
            return

        if not await is_bot_admin(update.effective_user.id):
            await update.message.reply_text("❌ Only admins can use this command.")
            return

        try:
            async with get_async_db_connection() as db:
                async with db.execute("""
                    SELECT 
                        username, join_date, referrer_username, is_certified,
                        COALESCE(referral_tier, 'None'), COALESCE(total_referrals, 0),
                        COALESCE(referrals_circle_builder, 0), COALESCE(referrals_bridge_builder, 0),
                        COALESCE(referrals_clan_creator, 0), COALESCE(referrals_tribe_master, 0),
                        COALESCE(referrals_backbone_legend, 0)
                    FROM members
                    WHERE user_id IS NOT NULL
                    ORDER BY join_date DESC
                """) as cursor:
                    rows = await cursor.fetchall()

            if not rows:
                await update.message.reply_text("ℹ️ No members found in the database yet.")
                return

            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow([
                "Username", "Join Date", "Referrer", "Certified", "Tier",
                "Total Referrals", "Circle Builders", "Bridge Builders",
                "Clan Creators", "Tribe Masters", "Backbone Legends"
            ])
            writer.writerows(rows)
            output.seek(0)

            await context.bot.send_document(
                chat_id=update.effective_user.id,
                document=io.BytesIO(output.getvalue().encode()),
                filename="members.csv",
                caption="📂 Members list export"
            )

        except aiosqlite.Error as db_error:
            logger.error(f"Database error during export_members: {db_error}")
            await update.message.reply_text("❌ Failed to export members due to a database error.")
        except Exception as e:
            logger.error(f"Unexpected error during export_members: {e}")
            await update.message.reply_text("❌ An unexpected error occurred during export.")

    async def export_activity(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await is_bot_admin(update.effective_user.id):
            await update.message.reply_text("❌ Admin access required.")
            return

        try:
            async with get_async_db_connection() as db:
                async with db.execute("""
                    SELECT user_id, command_used, timestamp
                    FROM user_interactions
                    ORDER BY timestamp DESC
                    LIMIT 1000
                """) as cursor:
                    rows = await cursor.fetchall()

            if not rows:
                await update.message.reply_text("ℹ️ No activity logs found yet.")
                return

            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["User ID", "Command Used", "Timestamp"])
            for row in rows:
                writer.writerow(row)

            output.seek(0)
            await update.message.reply_document(
                document=io.BytesIO(output.getvalue().encode()),
                filename="admin_activity.csv",
                caption="📊 Admin Activity Log Export"
            )

        except Exception as e:
            logger.error(f"Error exporting admin activity logs: {e}")
            await update.message.reply_text("❌ Couldn't export activity logs.")

    async def export_insights(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not await is_bot_admin(update.effective_user.id):
            await update.message.reply_text("❌ Admin access required")
            return

        args = context.args
        country = None
        days = 30
        cutoff_date = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%d")

        if args:
            if len(args) == 1:
                if args[0].isdigit():
                    days = int(args[0])
                else:
                    country = args[0].strip().title()
            elif len(args) >= 2:
                country = args[0].strip().title()
                if args[1].isdigit():
                    days = int(args[1])
                else:
                    await update.message.reply_text("❌ Second argument must be number of days.")
                    return

        try:
            async with get_async_db_connection() as db:
                if country:
                    async with db.execute("""
                        SELECT 
                            m.user_id,
                            m.username,
                            (SELECT COUNT(*) FROM test_attempts t WHERE t.user_id = m.user_id) as lessons_completed,
                            (SELECT COUNT(*) FROM milestone_achievements ma WHERE ma.user_id = m.user_id) as milestone_count,
                            m.last_active
                        FROM members m
                        WHERE m.country = ? AND m.user_id IS NOT NULL
                        ORDER BY m.last_active DESC
                    """, (country,)) as cursor:
                        user_rows = await cursor.fetchall()

                    async with db.execute("""
                        SELECT 
                            metric_date,
                            total_members,
                            active_members,
                            circle_builders,
                            bridge_builders,
                            clan_creators,
                            tribe_masters,
                            backbone_legends,
                            lessons_completed_total
                        FROM community_metrics
                        WHERE country = ? AND metric_date >= date('now', ?)
                        ORDER BY metric_date DESC
                    """, (country, f'-{days} days')) as cursor:
                        community_rows = await cursor.fetchall()

                    user_csv = io.StringIO()
                    user_writer = csv.writer(user_csv)
                    user_writer.writerow(["User ID", "Username", "Lessons Completed", "Milestones", "Last Active"])
                    user_writer.writerows(user_rows)
                    user_csv.seek(0)

                    community_csv = io.StringIO()
                    community_writer = csv.writer(community_csv)
                    community_writer.writerow([
                        "Metric Date", "Total Members", "Active Members",
                        "Circle Builders", "Bridge Builders", "Clan Creators",
                        "Tribe Masters", "Backbone Legends", "Lessons Completed Total"
                    ])
                    community_writer.writerows(community_rows)
                    community_csv.seek(0)

                    await update.message.reply_document(
                        document=io.BytesIO(user_csv.getvalue().encode()),
                        filename=f"user_metrics_{country.lower()}_{len(user_rows)}.csv",
                        caption=f"📊 User Metrics Export for {country}"
                    )
                    await update.message.reply_document(
                        document=io.BytesIO(community_csv.getvalue().encode()),
                        filename=f"community_metrics_{country.lower()}_{days}_days.csv",
                        caption=f"📊 Community Metrics Export for {country} (Last {days} Days)"
                    )
                else:
                    async with db.execute("""
                        SELECT 
                            m.user_id,
                            m.username,
                            (SELECT COUNT(*) FROM test_attempts t WHERE t.user_id = m.user_id) as lessons_completed,
                            (SELECT COUNT(*) FROM milestone_achievements ma WHERE ma.user_id = m.user_id) as milestone_count,
                            m.last_active
                        FROM members m
                        WHERE m.user_id IS NOT NULL
                        ORDER BY m.last_active DESC
                    """) as cursor:
                        user_rows = await cursor.fetchall()

                    async with db.execute("""
                        SELECT 
                            metric_date,
                            total_members,
                            active_members,
                            circle_builders,
                            bridge_builders,
                            clan_creators,
                            tribe_masters,
                            backbone_legends,
                            lessons_completed_total
                        FROM community_metrics
                        WHERE metric_date >= date('now', ?)
                        ORDER BY metric_date DESC
                    """, (f'-{days} days',)) as cursor:
                        community_rows = await cursor.fetchall()

                    user_csv = io.StringIO()
                    user_writer = csv.writer(user_csv)
                    user_writer.writerow(["User ID", "Username", "Lessons Completed", "Milestones", "Last Active"])
                    user_writer.writerows(user_rows)
                    user_csv.seek(0)

                    community_csv = io.StringIO()
                    community_writer = csv.writer(community_csv)
                    community_writer.writerow([
                        "Metric Date", "Total Members", "Active Members",
                        "Circle Builders", "Bridge Builders", "Clan Creators",
                        "Tribe Masters", "Backbone Legends", "Lessons Completed Total"
                    ])
                    community_writer.writerows(community_rows)
                    community_csv.seek(0)

                    await update.message.reply_document(
                        document=io.BytesIO(user_csv.getvalue().encode()),
                        filename=f"member_insights_{len(user_rows)}.csv",
                        caption="📊 User Metrics Export"
                    )
                    await update.message.reply_document(
                        document=io.BytesIO(community_csv.getvalue().encode()),
                        filename=f"community_metrics_last_{days}_days.csv",
                        caption=f"📊 Community Metrics Export (Last {days} Days)"
                    )

        except aiosqlite.Error as db_error:
            logger.error(f"Database error during export_insights: {db_error}")
            await update.message.reply_text("❌ Failed to export insights due to a database error.")
        except Exception as e:
            logger.error(f"Unexpected error during export_insights: {e}")
            await update.message.reply_text("❌ An unexpected error occurred during export.")

    async def export_deals(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_id = update.effective_user.id

        if user_id not in ADMIN_IDS:
            await update.message.reply_text("⛔ Only admins can export deal insights.")
            return

        deals = await db_fetchall("SELECT * FROM partner_deals")
        if not deals:
            await update.message.reply_text("📬 No deal records to export.")
            return

        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=deals[0].keys())
        writer.writeheader()
        for row in deals:
            writer.writerow(row)

        output.seek(0)
        await update.message.reply_document(
            document=io.BytesIO(output.getvalue().encode()),
            filename="mfb_partner_deals.csv",
            caption="📅 Exported Partner Deals"
        )

    def register_export_handlers(self, app: Application):
        """Register all export command handlers"""
        app.add_handler(CommandHandler("export_members", self.export_members))
        app.add_handler(CommandHandler("export_activity", self.export_activity))
        app.add_handler(CommandHandler("export_test_metrics", self.export_test_metrics))
        app.add_handler(CommandHandler("export_insights", self.export_insights))
        app.add_handler(CommandHandler("export_deals", self.export_deals))