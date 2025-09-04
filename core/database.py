# core/database.py
import os
import logging
from typing import AsyncGenerator, Optional
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncSession, 
    create_async_engine, 
    async_sessionmaker,
    AsyncEngine
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.pool import NullPool
from sqlalchemy import text
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Logger
logger = logging.getLogger(__name__)

# Base class for all models
Base = declarative_base()

class DatabaseManager:
    """
    Async PostgreSQL database manager using SQLAlchemy.
    Handles connection pooling, session management, and health checks.
    """
    
    def __init__(self):
        self.engine: Optional[AsyncEngine] = None
        self.session_factory: Optional[async_sessionmaker[AsyncSession]] = None
        self._initialized = False
    
    def initialize(self, database_url: Optional[str] = None) -> None:
        """Initialize the database engine and session factory."""
        if self._initialized:
            return
            
        # Build database URL from environment variables
        if not database_url:
            db_user = os.getenv("DB_USER", "mfb_user")
            db_password = os.getenv("DB_PASSWORD", "mfb_password")
            db_host = os.getenv("DB_HOST", "localhost")
            db_port = os.getenv("DB_PORT", "5432")
            db_name = os.getenv("DB_NAME", "mfb_bot")
            
            database_url = f"postgresql+asyncpg://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"
        
        # Create async engine with optimized settings
        self.engine = create_async_engine(
            database_url,
            echo=os.getenv("SQL_DEBUG", "false").lower() == "true",  # Log SQL queries in debug mode
            pool_size=10,  # Connection pool size
            max_overflow=20,  # Additional connections beyond pool_size
            pool_pre_ping=True,  # Verify connections before use
            pool_recycle=3600,  # Recycle connections after 1 hour
            connect_args={
                "server_settings": {
                    "application_name": "mfb_telegram_bot",
                }
            }
        )
        
        # Create session factory
        self.session_factory = async_sessionmaker(
            self.engine,
            class_=AsyncSession,
            expire_on_commit=False,  # Keep objects accessible after commit
            autoflush=False,  # Manual control over flushing
            autocommit=False   # Manual transaction control
        )
        
        self._initialized = True
        logger.info("Database engine initialized successfully")
    
    @asynccontextmanager
    async def get_session(self) -> AsyncGenerator[AsyncSession, None]:
        """
        Async context manager for database sessions.
        Provides automatic session cleanup and error handling.
        """
        if not self._initialized:
            raise RuntimeError("Database not initialized. Call initialize() first.")
        
        async with self.session_factory() as session:
            try:
                yield session
            except Exception as e:
                await session.rollback()
                logger.error(f"Database session error: {e}")
                raise
            finally:
                await session.close()
    
    async def create_all_tables(self) -> None:
        """Create all tables defined in models."""
        if not self._initialized:
            raise RuntimeError("Database not initialized. Call initialize() first.")
            
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("All database tables created successfully")
    
    async def health_check(self) -> bool:
        """Check database connectivity and return health status."""
        if not self._initialized:
            return False
            
        try:
            async with self.get_session() as session:
                result = await session.execute(text("SELECT 1"))
                return result.scalar() == 1
        except Exception as e:
            logger.error(f"Database health check failed: {e}")
            return False
    
    async def close(self) -> None:
        """Close database connections and cleanup."""
        if self.engine:
            await self.engine.dispose()
            logger.info("Database connections closed")
    
    def get_database_url(self) -> str:
        """Get the current database URL (without password for logging)."""
        if not self.engine:
            return "Not initialized"
        
        url = str(self.engine.url)
        # Hide password in logs
        if "@" in url:
            parts = url.split("@")
            user_pass = parts[0].split("://")[1]
            if ":" in user_pass:
                user = user_pass.split(":")[0]
                parts[0] = f"{url.split('://')[0]}://{user}:***"
            url = "@".join(parts)
        
        return url

# Global database manager instance
db_manager = DatabaseManager()

# Convenience functions that match the existing db_utils.py interface
@asynccontextmanager
async def get_async_db_session():
    """
    Async context manager for database sessions.
    Replacement for get_async_db_connection() from db_utils.py
    """
    async with db_manager.get_session() as session:
        yield session

def get_database_url() -> str:
    """
    Get database URL for Alembic and other utilities.
    Builds URL from environment variables or returns default.
    """
    db_user = os.getenv("DB_USER", "mfb_user")
    db_password = os.getenv("DB_PASSWORD", "mfb_password")
    db_host = os.getenv("DB_HOST", "localhost")
    db_port = os.getenv("DB_PORT", "5432")
    db_name = os.getenv("DB_NAME", "mfb_bot")
    
    return f"postgresql+asyncpg://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"

# Initialize database on module import if environment variables are present
if all(os.getenv(var) for var in ["DB_USER", "DB_PASSWORD", "DB_HOST", "DB_NAME"]):
    db_manager.initialize()
    logger.info("Database auto-initialized from environment variables")
else:
    logger.warning("Database not auto-initialized. Missing environment variables.")