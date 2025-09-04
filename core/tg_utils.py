# core/tg_utils.py
# Standard library

# Third-party
from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes
from telegram.helpers import escape_markdown
from telegram.constants import ChatType

# Intra-project
from core.config import ADMIN_IDS, logger
from core.database import db_manager
from models import Member

async def is_bot_admin(user_id: int) -> bool:
    if user_id in ADMIN_IDS:
        return True
    try:
        async with db_manager.get_session() as session:
            stmt = select(Member.user_id).where(
                Member.user_id == user_id,
                Member.is_bot_admin
            ).limit(1)
            result = await session.execute(stmt)
            return result.scalar_one_or_none() is not None
    except Exception as e:
        logger.error(f"Database error checking admin status: {e}")
        return False

async def is_group_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if not update.effective_chat or update.effective_chat.type not in [ChatType.GROUP, ChatType.SUPERGROUP]:
        return False
    try:
        chat_id = update.effective_chat.id
        if not update.effective_user:
            return False
        user_id = update.effective_user.id
        admins = await context.bot.get_chat_administrators(chat_id)
        return any(admin.user.id == user_id for admin in admins)
    except Exception as e:
        logger.error(f"Unexpected error during admin check: {e}")
        return False

async def is_registered_member(user_id: int) -> bool:
    try:
        async with db_manager.get_session() as session:
            stmt = select(Member.user_id).where(Member.user_id == user_id).limit(1)
            result = await session.execute(stmt)
            return result.scalar_one_or_none() is not None
    except Exception as e:
        logger.error(f"Database error checking member registration: {e}")
        return False

async def is_certified_member(username: str) -> bool:
    try:
        async with db_manager.get_session() as session:
            stmt = select(Member.user_id).where(
                Member.username == username,
                Member.is_certified
            ).limit(1)
            result = await session.execute(stmt)
            return result.scalar_one_or_none() is not None
    except Exception as e:
        logger.error(f"Database error checking member certification: {e}")
        return False
        
def mention_markdown(user_id: int, name: str) -> str:
    safe_name = escape_markdown(name, version=2)
    return f"[{safe_name}](tg://user?id={user_id})"
