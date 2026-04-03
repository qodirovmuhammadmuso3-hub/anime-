from typing import Any, Awaitable, Callable, Dict
from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject
from cachetools import TTLCache
import time
import os

class ThrottlingMiddleware(BaseMiddleware):
    def __init__(self, slow_mode_delay: float = 0.5):
        self.cache = TTLCache(maxsize=10000, ttl=slow_mode_delay)
        super().__init__()

    async def __call__(
        self,
        handler: Callable[[TelegramObject, Dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: Dict[str, Any],
    ) -> Any:
        if not isinstance(event, Message):
            return await handler(event, data)

        user_id = event.from_user.id
        admin_id = int(os.getenv("ADMIN_ID", 0))
        
        if user_id == admin_id:
            return await handler(event, data)
            
        if user_id in self.cache:
            return # Skip if too fast
        
        self.cache[user_id] = True
        return await handler(event, data)
