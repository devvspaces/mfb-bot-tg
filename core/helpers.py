# core/helpers.py

from sqlalchemy import select, update, delete
from datetime import datetime, timezone, timedelta

from core.database import db_manager
from core.config import logger
from models import Member, HelpAgreement, PendingAccountTransfer, TransferStatus

async def refresh_username(user_id: int, new_username: str):
    """Updates the member's username if it has changed."""
    try:
        async with db_manager.get_session() as session:
            stmt = (
                update(Member)
                .where(Member.user_id == user_id)
                .values(username=new_username or "")
            )
            await session.execute(stmt)
            await session.commit()
    except Exception as e:
        logger.warning(f"Username refresh failed for user_id {user_id}: {e}")

async def check_auto_approve_transfers(user_id: int, bot):
    """Check and apply auto-approval for transfer requests if 14 days have passed."""
    try:
        async with db_manager.get_session() as session:
            # Get pending transfer where this user is new_user_id
            transfer_stmt = select(PendingAccountTransfer).where(
                PendingAccountTransfer.new_user_id == user_id,
                PendingAccountTransfer.status == TransferStatus.PENDING
            )
            transfer_result = await session.execute(transfer_stmt)
            transfer = transfer_result.scalar_one_or_none()

            if not transfer:
                return  # No pending transfer

            if datetime.now(timezone.utc) < transfer.expires_at:
                return  # Not yet due for auto-approval

            old_id = transfer.old_user_id
            new_id = transfer.new_user_id

            # Fetch usernames for record update
            old_member_stmt = select(Member.username).where(Member.user_id == old_id)
            old_member_result = await session.execute(old_member_stmt)
            old_member = old_member_result.scalar_one_or_none()

            new_member_stmt = select(Member.username).where(Member.user_id == new_id)
            new_member_result = await session.execute(new_member_stmt)
            new_member = new_member_result.scalar_one_or_none()

            if not old_member or not new_member:
                return

            new_username = new_member.username

            # Perform account transfer - update old member record with new user_id and username
            update_old_stmt = (
                update(Member)
                .where(Member.user_id == old_id)
                .values(user_id=new_id, username=new_username)
            )
            await session.execute(update_old_stmt)

            # Delete new member record (now that old record has the new user_id)
            delete_new_stmt = delete(Member).where(Member.user_id == new_id)
            await session.execute(delete_new_stmt)

            # Mark transfer as approved
            transfer.approve(auto_approved=True)

            await session.commit()

            logger.info(f"Auto-approved transfer from {old_id} to {new_id}.")

            # Notify user
            await bot.send_message(
                chat_id=new_id,
                text="✅ *Your account transfer request has been auto-approved after 14 days.*",
                parse_mode="Markdown"
            )

    except Exception as e:
        logger.error(f"[Auto-Approve Transfer] Error: {e}", exc_info=True)

async def reassign_referrals_if_overdue(user_id: int):
    """Reassign referrals and simulated referrals to owed member if 1 day before expiry AND overdue."""
    async with db_manager.get_session() as session:
        # 🔍 Step 1: Check expiry date
        member_stmt = select(Member.expiry_date, Member.simulated_referrals).where(
            Member.user_id == user_id,
            Member.is_certified
        )
        member_result = await session.execute(member_stmt)
        member_row = member_result.fetchone()
        
        if not member_row or not member_row.expiry_date:
            return

        expiry_date = member_row.expiry_date
        if datetime.now(timezone.utc).date() != (expiry_date - timedelta(days=1)).date():
            return  # Not 1 day before expiry yet

        # 🔍 Step 2: Check overdue help repayment
        from models import HelpStatus
        overdue_stmt = (
            select(HelpAgreement.helper_id)
            .where(
                HelpAgreement.seeker_id == user_id,
                HelpAgreement.status == HelpStatus.ACCEPTED,
                HelpAgreement.repaid_at.is_(None),
                HelpAgreement.deadline_at < datetime.now(timezone.utc)
            )
            .order_by(HelpAgreement.deadline_at.asc())
            .limit(1)
        )
        overdue_result = await session.execute(overdue_stmt)
        overdue_row = overdue_result.fetchone()
        
        if not overdue_row:
            return

        helper_id = overdue_row.helper_id

        # 🔍 Step 3: Fetch helper details
        helper_stmt = select(Member.username).where(Member.user_id == helper_id)
        helper_result = await session.execute(helper_stmt)
        helper_row = helper_result.fetchone()
        
        if not helper_row:
            return

        helper_username = helper_row.username
        simulated_from_ower = member_row.simulated_referrals or 0

        # 🔁 Step 4: Reassign referrals to owed member
        referral_stmt = (
            update(Member)
            .where(Member.referrer_id == user_id)
            .values(referrer_id=helper_id, referrer_username=helper_username)
        )
        await session.execute(referral_stmt)

        # ➕ Step 5: Add simulated_referrals to helper
        if simulated_from_ower > 0:
            simulated_stmt = (
                update(Member)
                .where(Member.user_id == helper_id)
                .values(simulated_referrals=Member.simulated_referrals + simulated_from_ower)
            )
            await session.execute(simulated_stmt)

        await session.commit()

