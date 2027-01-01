from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING

import twitchio
from twitchio.ext import commands

from alfrd_bot.components.stats import format_count, format_duration

if TYPE_CHECKING:
    from alfrd_bot.bot import Bot

LOGGER = logging.getLogger(__name__)
COMMANDS_URL = "https://bot.alfrd.foo/commands/"
GIT_DIR = Path(__file__).parents[2] / ".git"


def read_commit(git_dir: Path) -> str | None:
    """Read the short hash of the current commit, or return None when the bot does not run from a repository."""
    try:
        head = (git_dir / "HEAD").read_text().strip()
        if not head.startswith("ref: "):
            return head[:7]
        ref = head.removeprefix("ref: ")
        if (git_dir / ref).exists():
            return (git_dir / ref).read_text()[:7]
        # Git moves branches that have not changed for a while to one file.
        lines = (git_dir / "packed-refs").read_text().splitlines()
    except OSError:
        return None
    return next((line[:7] for line in lines if line.endswith(f" {ref}")), None)


class GeneralCommands(commands.Component):
    def __init__(self, bot: Bot) -> None:
        self.bot = bot
        self._started_at = time.monotonic()
        # Read once, so it stays the commit that is running after the files are updated.
        self._commit = read_commit(GIT_DIR)

    @commands.command(aliases=["commands", "command", "cmds", "cmd", "commandlist", "docs", "documentation", "guide"])
    @commands.cooldown(rate=1, per=5, key=commands.BucketType.channel)
    async def help(self, ctx: commands.Context) -> None:
        """Show a link to the list of commands."""
        await ctx.reply(f"All my commands: {COMMANDS_URL}")

    @commands.command()
    @commands.cooldown(rate=1, per=5, key=commands.BucketType.channel)
    async def ping(self, ctx: commands.Context) -> None:
        """Show the response time of Twitch and the state of the bot."""
        start = time.monotonic()
        try:
            await self.bot.fetch_users(ids=[self.bot.own_id])
            parts = [f"Pong! 🏓 {(time.monotonic() - start) * 1000:.0f}ms"]
        except twitchio.HTTPException as error:
            LOGGER.error("Could not measure the response time of Twitch: %s", error)
            parts = ["Pong! 🏓"]
        parts.append(f"{format_duration(time.monotonic() - self._started_at)} uptime")
        parts.append(format_count(len(await self.bot.storage.get_channels()), "channel"))
        if self._commit:
            parts.append(f"commit {self._commit}")
        await ctx.reply(" • ".join(parts))
