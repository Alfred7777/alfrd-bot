from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING
from urllib.parse import quote

import httpx2
from twitchio.ext import commands

from alfrd_bot.api import Player, Session

if TYPE_CHECKING:
    from alfrd_bot.bot import Bot

LOGGER = logging.getLogger(__name__)
SPLIT_LABELS = {
    "nether": "nethers",
    "first_structure": "first structures",
    "second_structure": "second structures",
    "first_portal": "first portals",
    "stronghold": "strongholds",
    "end": "end enters",
    "finish": "finishes",
}
# Lowest elo of each rank, from the highest rank.
RANKS = (
    (2000, "Netherite"),
    (1800, "Diamond III"),
    (1650, "Diamond II"),
    (1500, "Diamond I"),
    (1400, "Emerald III"),
    (1300, "Emerald II"),
    (1200, "Emerald I"),
    (1100, "Gold III"),
    (1000, "Gold II"),
    (900, "Gold I"),
    (800, "Iron III"),
    (700, "Iron II"),
    (600, "Iron I"),
    (500, "Coal III"),
    (400, "Coal II"),
    (0, "Coal I"),
)


def format_flag(country: str) -> str:
    """Turn a two-letter country code into a flag emoji."""
    return "".join(chr(ord("🇦") + ord(letter) - ord("a")) for letter in country.lower())


def format_time(milliseconds: int) -> str:
    minutes, seconds = divmod(milliseconds // 1000, 60)
    return f"{minutes:02}:{seconds:02}"


def format_elo(player: Player, url: str) -> str:
    name = f"{format_flag(player.country)} {player.nickname}" if player.country else player.nickname
    if player.elo is None:
        parts = [f"{name} Elo: unranked"]
    else:
        parts = [f"{name} Elo: {player.elo}" + (f" ({player.peak_elo} Peak)" if player.peak_elo else "")]
        rank = next(name for lowest, name in RANKS if player.elo >= lowest)
        parts.append(rank + (f" (#{player.rank})" if player.rank else ""))
    if games := player.wins + player.losses:
        parts.append(f"W/L {player.wins}/{player.losses} ({player.wins / games:.1%})")
    if player.matches:
        parts.append(f"{player.matches} Matches")
    if player.best_time_ms is not None:
        average = f" ({format_time(player.average_time_ms)} avg)" if player.average_time_ms else ""
        parts.append(f"{format_time(player.best_time_ms)} pb{average}")
    if player.matches:
        parts.append(f"{player.forfeits / player.matches:.1%} FF Rate")
    if player.phase_points:
        parts.append(f"{player.phase_points} Phase Points")
    parts.append(url)
    return " • ".join(parts)


def format_session(nickname: str, session: Session, now: float, url: str) -> str:
    hours, minutes = divmod(session.active_seconds // 60, 60)
    ago = max(0, int(now - session.last_run_at)) // 60
    last_run = f"{ago // 60}h ago" if ago >= 60 else f"{ago}m ago"

    parts = [f"{nickname} Session Stats ({hours}h{minutes:02}m, {last_run}):"]
    for split, (count, average) in session.splits.items():
        details = f"{average} avg"
        if split == "nether":
            details += f", {session.nethers_per_hour:.2f} nph"
            if session.resets_per_enter:
                details += f", {session.resets_per_enter:.0f} rpe"
        parts.append(f"{SPLIT_LABELS[split]}: {count} ({details})")
    parts.append(url)
    return " • ".join(parts)


class StatsCommands(commands.Component):
    """Statistics of a given player, or of a linked account that depends on the prefix.

    With "!" it is the account of the channel. With "+" it is the account of whoever types the command.
    """

    def __init__(self, bot: Bot) -> None:
        self.bot = bot

    async def _get_linked_uuid(self, ctx: commands.Context) -> str | None:
        """Pick the linked account for the prefix, or tell the chat that there is none."""
        if ctx.prefix == "!":
            user_id = ctx.channel.id
            missing = "The streamer has no linked Minecraft account. They can add one with +link <nickname>."
        else:
            user_id = ctx.chatter.id
            missing = "You have no linked Minecraft account. Add one with +link <nickname>."
        uuid = await self.bot.storage.get_link(user_id)
        if uuid is None:
            await ctx.reply(missing)
        return uuid

    @commands.command()
    @commands.cooldown(rate=1, per=5, key=commands.BucketType.channel)
    async def elo(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show Ranked statistics of a player."""
        identifier = nickname or await self._get_linked_uuid(ctx)
        if identifier is None:
            return
        try:
            player = await self.bot.api.get_player(identifier)
        except httpx2.HTTPError as error:
            LOGGER.error("MCSR Ranked request failed: %r", error)
            await ctx.reply("MCSR Ranked is not responding. Try again later.")
            return
        if player is None:
            await ctx.reply("That player has no MCSR Ranked profile.")
            return
        url = await self.bot.api.shorten(f"https://mcsrranked.com/stats/{player.nickname}")
        await ctx.reply(format_elo(player, url))

    @commands.command()
    @commands.cooldown(rate=1, per=5, key=commands.BucketType.channel)
    async def session(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the current PaceMan session of a player."""
        uuid = None if nickname else await self._get_linked_uuid(ctx)
        if nickname is None and uuid is None:
            return
        try:
            if uuid:
                # Links store UUIDs, but PaceMan needs the current nickname.
                nickname = await self.bot.api.get_nickname(uuid)
            session = await self.bot.api.get_session(nickname) if nickname else None
        except httpx2.HTTPError as error:
            LOGGER.error("PaceMan or Mojang request failed: %r", error)
            await ctx.reply("PaceMan is not responding. Try again later.")
            return
        if nickname is None or session is None:
            await ctx.reply("I couldn't find that player on PaceMan.")
            return
        if not session.splits:
            await ctx.reply(f"{nickname}: no runs on PaceMan in the last 24 hours")
            return
        url = await self.bot.api.shorten(f"https://paceman.gg/stats/player/{quote(nickname, safe='')}")
        await ctx.reply(format_session(nickname, session, time.time(), url))

    @commands.command()
    @commands.cooldown(rate=1, per=5)
    async def link(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Link a Minecraft account to your Twitch account."""
        if nickname is None:
            await ctx.reply("Type +link <Minecraft nickname>.")
            return
        try:
            account = await self.bot.api.get_account(nickname)
        except httpx2.HTTPError as error:
            LOGGER.error("Mojang request failed: %r", error)
            await ctx.reply("Minecraft services are not responding. Try again later.")
            return
        if account is None:
            await ctx.reply("I couldn't find that Minecraft account.")
            return
        uuid, name = account
        await self.bot.storage.save_link(ctx.chatter.id, uuid)
        await ctx.reply(f"Successfully linked your Twitch account to Minecraft account: {name}")

    @commands.command()
    @commands.cooldown(rate=1, per=5)
    async def unlink(self, ctx: commands.Context) -> None:
        """Remove the Minecraft account linked to your Twitch account."""
        await self.bot.storage.remove_link(ctx.chatter.id)
        await ctx.reply("Your Twitch account has no linked Minecraft account now.")
