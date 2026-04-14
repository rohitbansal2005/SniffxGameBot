import asyncpg
import json
import logging
from typing import Optional, Dict, List
from .config import Config

logger = logging.getLogger(__name__)

class Database:
    def __init__(self):
        self.pool: Optional[asyncpg.Pool] = None

    async def connect(self):
        """Initialize connection pool for Postgres."""
        if not self.pool:
            try:
                self.pool = await asyncpg.create_pool(Config.DATABASE_URL)
                logger.info("Connected to PostgreSQL pool.")
                await self.init_db()
            except Exception as e:
                logger.error(f"Failed to connect to Postgres: {e}")
                raise

    async def init_db(self):
        async with self.pool.acquire() as conn:
            # User Statistics
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id BIGINT PRIMARY KEY,
                    username TEXT,
                    wins INTEGER DEFAULT 0,
                    losses INTEGER DEFAULT 0,
                    coins INTEGER DEFAULT 100
                )
            """)
            # Active Game Persistence
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS active_games (
                    chat_id BIGINT PRIMARY KEY,
                    game_data TEXT
                )
            """)
            logger.info("Database tables initialized.")

    async def update_user_stats(self, user_id: int, username: str, won: bool):
        async with self.pool.acquire() as conn:
            # Ensure user exists (Postgres upsert syntax)
            await conn.execute("""
                INSERT INTO users (user_id, username) 
                VALUES ($1, $2) 
                ON CONFLICT (user_id) DO UPDATE SET username = EXCLUDED.username
            """, user_id, username)
            
            if won:
                await conn.execute("UPDATE users SET wins = wins + 1, coins = coins + 50 WHERE user_id = $1", user_id)
            else:
                await conn.execute("UPDATE users SET losses = losses + 1 WHERE user_id = $1", user_id)

    async def get_user(self, user_id: int) -> Optional[Dict]:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM users WHERE user_id = $1", user_id)
            if row:
                return {
                    "id": row['user_id'], 
                    "name": row['username'], 
                    "wins": row['wins'], 
                    "losses": row['losses'], 
                    "coins": row['coins']
                }
        return None

    async def get_top_players(self, limit: int = 10) -> List:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch("SELECT username, wins FROM users ORDER BY wins DESC LIMIT $1", limit)
            return [(r['username'], r['wins']) for r in rows]

    async def save_game(self, chat_id: int, data: str):
        async with self.pool.acquire() as conn:
            await conn.execute("""
                INSERT INTO active_games (chat_id, game_data) 
                VALUES ($1, $2) 
                ON CONFLICT (chat_id) DO UPDATE SET game_data = EXCLUDED.game_data
            """, chat_id, data)

    async def remove_game(self, chat_id: int):
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM active_games WHERE chat_id = $1", chat_id)

    async def load_all_games(self) -> Dict[int, str]:
        if not self.pool: return {}
        async with self.pool.acquire() as conn:
            rows = await conn.fetch("SELECT chat_id, game_data FROM active_games")
            return {r['chat_id']: r['game_data'] for r in rows}

# Initialize global DB instance (needs to be connected in post_init)
db = Database()
