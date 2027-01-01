from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import httpx2
import twitchio
from twitchio.ext import commands

if TYPE_CHECKING:
    from alfrd_bot.bot import Bot

LOGGER = logging.getLogger(__name__)


class ChannelCommands(commands.Component):
    """Commands typed in the bot's own chat; they act on the channel of whoever types them."""

    def __init__(self, bot: Bot) -> None:
        self.bot = bot

    async def _find_account(self, ctx: commands.Context) -> str | None:
        """Return the nickname of the linked Minecraft account, or detect an account and link it."""
        if uuid := await self.bot.storage.get_link(ctx.chatter.id):
            return await self.bot.api.get_nickname(uuid)
        if ctx.chatter.name and (player := await self.bot.api.find_by_twitch(ctx.chatter.name)):
            await self.bot.storage.save_link(ctx.chatter.id, player.uuid)
            return player.nickname
        return None

    @commands.command(
        extras={"details": "Works only in the bot's chat. First type `/mod alfrdBot` in your own chat."},
    )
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
            await ctx.reply("I couldn't join your channel. Check if I'm not banned and try again.")
            return
        if not is_moderator:
            await ctx.reply("First type /mod alfrdBot in your chat, then type +join here again.")
            return
        try:
            nickname = await self._find_account(ctx)
        except httpx2.HTTPError as error:
            LOGGER.error("Could not check the Minecraft account of %s: %r", ctx.chatter.id, error)
            account = (
                "I can't check your Minecraft account right now. If you haven't linked one, type +link <nickname>."
            )
        else:
            if nickname:
                account = f"Linked Minecraft account: {nickname}. If it's wrong, type +link <nickname>. peepoHappy"
            else:
                account = "I couldn't find your Minecraft account. Type +link <nickname> to add it."
        await ctx.reply(f"I'm in your channel now. {account}")

    @commands.command(extras={"details": "Works only in the bot's chat."})
    @commands.cooldown(rate=1, per=10)
    async def leave(self, ctx: commands.Context) -> None:
        """Remove the bot from your channel."""
        if ctx.channel.id != self.bot.own_id or ctx.chatter.id == self.bot.own_id:
            return
        await self.bot.leave_channel(ctx.chatter.id)
        await ctx.reply("I've left your channel. Type +join here to add me again. peepoSad")
