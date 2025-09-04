# core/db_utils.py
# Standard library
import re
from contextlib import asynccontextmanager
from typing import Any, List, Optional, Dict

# Third-party
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from telegram import Update
from telegram.ext import ContextTypes
from telegram.constants import ChatType

# Intra-project
from core.config import ADMIN_IDS, logger
from core.database import db_manager

@asynccontextmanager
async def get_async_db_connection():
    """
    Async DB session for SQLAlchemy.
    Provides compatibility with existing aiosqlite code.
    """
    async with db_manager.get_session() as session:
        try:
            yield session
        except Exception as e:
            logger.error(f"Database operation error: {e}")
            raise

async def sanitize_user_input(input_str: str) -> str:
    """More comprehensive input sanitization."""
    if not input_str:
        return ""

    cleaned = re.sub(r'[^a-zA-Z0-9_\-@\.\s]', '', input_str)

    forbidden = ["DROP", "DELETE", "INSERT", "UPDATE", "--", "/*"]
    for word in forbidden:
        if word.lower() in cleaned.lower():
            raise ValueError("Invalid input detected")

    return cleaned.strip()

async def get_system_owner_username() -> Optional[str]:
    try:
        async with get_async_db_connection() as session:
            result = await session.execute(
                text("SELECT username FROM members WHERE is_bot_admin = true LIMIT 1")
            )
            row = result.fetchone()
            return row[0] if row else None
    except Exception as e:
        logger.error(f"Failed to fetch system owner: {e}")
        return None

async def db_execute_safe(query: str, params: tuple):
    """Async-safe execution of database transactions with rollback protection."""
    async with get_async_db_connection() as session:
        try:
            # Convert tuple params to dict for SQLAlchemy text()
            if params:
                param_dict = {f"param_{i}": val for i, val in enumerate(params)}
                # Replace ? placeholders with :param_0, :param_1, etc.
                sql_query = query
                for i in range(len(params)):
                    sql_query = sql_query.replace("?", f":param_{i}", 1)
                await session.execute(text(sql_query), param_dict)
            else:
                await session.execute(text(query))
            await session.commit()
        except Exception as e:
            await session.rollback()
            logger.critical(f"DB Error during execute_safe: {e}")
            raise

async def db_fetchall(query: str, params: tuple = ()) -> List[Dict[str, Any]]:
    async with get_async_db_connection() as session:
        try:
            # Convert tuple params to dict for SQLAlchemy text()
            if params:
                param_dict = {f"param_{i}": val for i, val in enumerate(params)}
                # Replace ? placeholders with :param_0, :param_1, etc.
                sql_query = query
                for i in range(len(params)):
                    sql_query = sql_query.replace("?", f":param_{i}", 1)
                result = await session.execute(text(sql_query), param_dict)
            else:
                result = await session.execute(text(query))
            
            # Convert rows to dictionaries
            rows = result.fetchall()
            return [dict(row._mapping) for row in rows]
        except Exception as e:
            logger.error(f"DB fetchall error: {e}")
            return []

async def db_fetchone(query: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
    async with get_async_db_connection() as session:
        try:
            # Convert tuple params to dict for SQLAlchemy text()
            if params:
                param_dict = {f"param_{i}": val for i, val in enumerate(params)}
                # Replace ? placeholders with :param_0, :param_1, etc.
                sql_query = query
                for i in range(len(params)):
                    sql_query = sql_query.replace("?", f":param_{i}", 1)
                result = await session.execute(text(sql_query), param_dict)
            else:
                result = await session.execute(text(query))
            
            # Convert row to dictionary
            row = result.fetchone()
            return dict(row._mapping) if row else None
        except Exception as e:
            logger.error(f"DB fetchone error: {e}")
            return None