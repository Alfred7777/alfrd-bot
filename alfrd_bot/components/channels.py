from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import twitchio
from twitchio.ext import commands

if TYPE_CHECKING:
    from alfrd_bot.bot import Bot

LOGGER = logging.getLogger(__name__)


class ChannelCommands(commands.Component):
    """Commands typed in the bot's own chat; they act on the channel of whoever types them."""

    def __init__(self, bot: Bot) -> None:
        self.bot = bot

    @commands.command()
    @commands.cooldown(rate=1, per=10)
    async def join(self, ctx: commands.Context) -> None:
        """Add the bot to your channel."""
        if ctx.channel.id != self.bot.own_id or ctx.chatter.id == self.bot.own_id:
            return
        try:
            is_moderator = await self.bot.is_moderator(ctx.chatter.id)
            if is_moderator:
                await self.bot.join_channel(ctx.chatter.id)
        except (twitchio.HTTPException, ValueError) as error:
            LOGGER.error("Could not join channel %s: %s", ctx.chatter.id, error)
            await ctx.reply("I couldn't join your channel. Check that I'm not banned there and try again.")
            return
        if not is_moderator:
            await ctx.reply("First type /mod alfrdBot in your chat, then type +join here again.")
            return
        await ctx.reply("I'm in your channel now. Type +leave here to remove me.")

    @commands.command()
    @commands.cooldown(rate=1, per=10)
    async def leave(self, ctx: commands.Context) -> None:
        """Remove the bot from your channel."""
        if ctx.channel.id != self.bot.own_id or ctx.chatter.id == self.bot.own_id:
            return
        await self.bot.leave_channel(ctx.chatter.id)
        await ctx.reply("I've left your channel. Type +join here to add me again.")
