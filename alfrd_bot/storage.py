from typing import Self

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS bot_token (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    token TEXT NOT NULL,
    refresh TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS channels (user_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS links (
    user_id TEXT PRIMARY KEY,
    minecraft_uuid TEXT NOT NULL
);
"""


class Storage:
    """The bot's token, joined channels and linked Minecraft accounts, kept in SQLite."""

    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._db = connection

    @classmethod
    async def open(cls, path: str) -> Self:
        connection = await aiosqlite.connect(path)
        await connection.executescript(SCHEMA)
        return cls(connection)

    async def close(self) -> None:
        await self._db.close()

    async def get_token(self) -> tuple[str, str] | None:
        async with self._db.execute("SELECT token, refresh FROM bot_token") as cursor:
            row = await cursor.fetchone()
        return (row[0], row[1]) if row else None

    async def save_token(self, token: str, refresh: str) -> None:
        await self._db.execute("INSERT OR REPLACE INTO bot_token VALUES (1, ?, ?)", (token, refresh))
        await self._db.commit()

    async def get_channels(self) -> list[str]:
        async with self._db.execute("SELECT user_id FROM channels") as cursor:
            return [row[0] async for row in cursor]

    async def add_channel(self, user_id: str) -> None:
        await self._db.execute("INSERT OR IGNORE INTO channels VALUES (?)", (user_id,))
        await self._db.commit()

    async def remove_channel(self, user_id: str) -> None:
        await self._db.execute("DELETE FROM channels WHERE user_id = ?", (user_id,))
        await self._db.commit()

    async def get_link(self, user_id: str) -> str | None:
        async with self._db.execute("SELECT minecraft_uuid FROM links WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
        return row[0] if row else None

    async def save_link(self, user_id: str, minecraft_uuid: str) -> None:
        await self._db.execute("INSERT OR REPLACE INTO links VALUES (?, ?)", (user_id, minecraft_uuid))
        await self._db.commit()

    async def remove_link(self, user_id: str) -> None:
        await self._db.execute("DELETE FROM links WHERE user_id = ?", (user_id,))
        await self._db.commit()
