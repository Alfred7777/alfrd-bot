from __future__ import annotations

import logging
import random
import re
import time
from typing import TYPE_CHECKING

import twitchio
from twitchio.ext import commands

if TYPE_CHECKING:
    from alfrd_bot.bot import Bot

LOGGER = logging.getLogger(__name__)
# Twitch puts the mention of the bot at the start of a reply.
PRAISE = re.compile(r"(?:@\S+\s+)?(good|bad)\s+bot\W*", re.IGNORECASE)
PRAISE_COOLDOWN = 30
GOOD_BOT_REPLIES = (
    "Thanks! That's a new PB for alfrdBot in being a good bot. peepoHappy",
    "alfrdBot Elo: 2001 (Peak) • Netherite • 100.0% Good Bot Rate EZ",
    "alfrdBot Overall Winrate: 1/0 (100.0%) EZ",
    "Good human. peepoHappy",
)
BAD_BOT_REPLY = "It was a bad seed. peepoSad"


class FunCommands(commands.Component):
    """Easter eggs that are not commands."""

    def __init__(self, bot: Bot) -> None:
        self.bot = bot
        self._praised_at: dict[str, float] = {}

    @commands.Component.listener()
    async def event_message(self, payload: twitchio.ChatMessage) -> None:
        """Answer "good bot" and "bad bot" when they are replies to the bot."""
        if payload.chatter.id == self.bot.own_id or payload.source_broadcaster is not None:
            return
        if payload.reply is None or payload.reply.parent_user.id != self.bot.own_id:
            return
        match = PRAISE.fullmatch(payload.text.strip())
        if match is None:
            return
        channel_id = payload.broadcaster.id
        now = time.monotonic()
        if now - self._praised_at.get(channel_id, float("-inf")) < PRAISE_COOLDOWN:
            return
        self._praised_at[channel_id] = now
        text = random.choice(GOOD_BOT_REPLIES) if match[1].lower() == "good" else BAD_BOT_REPLY
        try:
            if channel_id == self.bot.own_id or await self.bot.is_moderator(channel_id):
                await payload.broadcaster.send_message(text, sender=self.bot.own_id, reply_to_message_id=payload.id)
        except twitchio.HTTPException as error:
            LOGGER.error("Could not answer a good or bad bot message: %s", error)
