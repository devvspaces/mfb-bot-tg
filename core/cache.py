# core/cache.py
# Standard library
import asyncio
import time
import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

class UserCache:
    """
    A thread-safe, in-memory async user cache with TTL and automatic cleanup.
    Implements graceful shutdown and better resource management.

    Args:
        ttl (int): Time-to-live for cached entries (in seconds).
        max_size (int): Maximum number of entries to hold in memory.
    """

    def __init__(self, ttl: int = 300, max_size: int = 1000):
        self.cache: Dict[int, Dict[str, Any]] = {}
        self.ttl = ttl
        self.max_size = max_size
        self.lock = asyncio.Lock()
        self._shutdown_event = asyncio.Event()
        self.cleanup_task = asyncio.create_task(self._cleanup_loop())

    async def get(self, user_id: int) -> Optional[Any]:
        """
        Retrieve a cached entry if it's still valid.

        Args:
            user_id (int): User ID to retrieve from cache.

        Returns:
            Optional[Any]: Cached data if valid, otherwise None.
        """
        async with self.lock:
            entry = self.cache.get(user_id)
            if not entry:
                return None

            if time.time() < entry['expires']:
                return entry['data']
            
            del self.cache[user_id]
            return None

    async def set(self, user_id: int, data: Any) -> None:
        """
        Cache data for a user with expiration timestamp.

        Args:
            user_id (int): User ID to cache data for.
            data (Any): Data to cache.
        """
        async with self.lock:
            # Evict old entries if exceeding max_size
            if len(self.cache) >= self.max_size:
                to_remove = sorted(
                    self.cache.items(),
                    key=lambda x: x[1]['expires']
                )[:self.max_size // 10]
                for uid, _ in to_remove:
                    del self.cache[uid]

            self.cache[user_id] = {
                'data': data,
                'expires': time.time() + self.ttl  # Using expiration timestamp
            }

    async def _cleanup_loop(self) -> None:
        """
        Periodically cleans up expired cache entries in the background.
        Handles errors gracefully and logs them.
        """
        try:
            while not self._shutdown_event.is_set():
                async with self.lock:
                    now = time.time()
                    expired = [
                        uid for uid, entry in self.cache.items()
                        if now >= entry['expires']
                    ]
                    for uid in expired:
                        del self.cache[uid]

                await asyncio.sleep(self.ttl // 2)
        except Exception as e:
            logger.error(f"Cache cleanup loop failed: {e}", exc_info=True)
            raise
        finally:
            logger.debug("Cache cleanup loop stopped")

    async def clear(self) -> None:
        """Clear all cached entries"""
        async with self.lock:
            self.cache.clear()

    async def close(self) -> None:
        """
        Gracefully shuts down the cache:
        1. Signals cleanup loop to stop
        2. Waits for current operations to complete
        3. Clears all cached entries
        4. Cancels the cleanup task
        """
        self._shutdown_event.set()
        
        # Wait for current operations to complete
        async with self.lock:
            pass
            
        await self.clear()
        
        if not self.cleanup_task.done():
            self.cleanup_task.cancel()
            try:
                await self.cleanup_task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.error(f"Error during cache shutdown: {e}", exc_info=True)

        logger.info("Cache shutdown completed")

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()