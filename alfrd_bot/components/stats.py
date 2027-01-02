from __future__ import annotations

import logging
import re
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING
from urllib.parse import quote

import httpx2
from twitchio.ext import commands

from alfrd_bot.api import AAStats, Leaderboard, Match, PacemanRecord, Player, Run, Session, Versus, WeeklyRace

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
AA_SPLIT_LABELS = {
    "nether": "nethers",
    "bastion": "bastions",
    "fortress": "fortresses",
    "stronghold": "strongholds",
    "end": "end enters",
    "elytra": "elytras",
    "credits": "end exits",
    "finish": "finishes",
}
SEED_LABELS = {
    "VILLAGE": "VILLAGE",
    "RUINED_PORTAL": "RP",
    "BURIED_TREASURE": "BT",
    "SHIPWRECK": "SHIP",
    "DESERT_TEMPLE": "TEMPLE",
}
BASTION_LABELS = {"BRIDGE": "BRIDGE", "TREASURE": "TREASURE", "HOUSING": "HOUSING", "STABLES": "STABLES"}
AA_DAYS = 30
TODAY_HOURS = 12
# An average month in seconds.
MONTH = 2_629_800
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
    return f"{minutes}:{seconds:02}"


def format_count(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def format_elo(player: Player, url: str, season: int | None = None) -> str:
    name = f"{format_flag(player.country)} {player.nickname}" if player.country else player.nickname
    if season:
        name += f" Season {season}"
    if player.elo is None:
        parts = [f"{name} Elo: unranked"]
    else:
        peak = ""
        if player.peak_elo:
            peak = " (Peak)" if player.peak_elo == player.elo else f" ({player.peak_elo} Peak)"
        parts = [f"{name} Elo: {player.elo}{peak}"]
        rank = next(name for lowest, name in RANKS if player.elo >= lowest)
        parts.append(rank + (f" (#{player.rank})" if player.rank else ""))
    if games := player.wins + player.losses:
        parts.append(f"W/L {player.wins}/{player.losses} ({player.wins / games:.1%})")
    if player.matches:
        parts.append(f"{player.matches} {'Match' if player.matches == 1 else 'Matches'}")
    if player.best_time_ms is not None:
        average = f" ({format_time(player.average_time_ms)} avg)" if player.average_time_ms else ""
        parts.append(f"{format_time(player.best_time_ms)} pb{average}")
    if player.matches:
        parts.append(f"{player.forfeits / player.matches:.1%} FF Rate")
    if player.phase_points:
        parts.append(f"{player.phase_points} Phase Points")
    parts.append(url)
    return " • ".join(parts)


def format_precise_time(milliseconds: int) -> str:
    return f"{format_time(milliseconds)}.{milliseconds % 1000:03}"


def format_duration(seconds: float) -> str:
    """Format a duration with at most three units, such as "2d, 12h, and 26m"."""
    units = (("mo", MONTH), ("d", 86400), ("h", 3600), ("m", 60), ("s", 1))
    months, left = divmod(max(0, int(seconds)), MONTH)
    first = 0 if months else next((i for i, (_, size) in enumerate(units) if left >= size), len(units) - 1)
    shown = units[first : first + 3]
    smallest = shown[-1][1]
    left = months * MONTH + round(left / smallest) * smallest
    parts = []
    for name, size in shown:
        count, left = divmod(left, size)
        if count:
            parts.append(f"{count}{name}")
    if len(parts) > 2:
        return f"{', '.join(parts[:-1])}, and {parts[-1]}"
    return " and ".join(parts) or "0s"


def format_race(race: WeeklyRace, place: int | None, nickname: str | None, now: float) -> str:
    """Show the leader and the player at the given place, or the nickname of a player who has no place."""
    leader = race.entries[0]
    parts = [
        f"Ranked Weekly Race #{race.id}",
        f"Rank #1: {format_precise_time(leader.value)} by {leader.nickname}",
    ]
    if place and place > 1:
        entry = race.entries[place - 1]
        parts.append(f"{entry.nickname}: {format_precise_time(entry.value)} (#{place})")
    elif nickname and place is None:
        parts.append(f"{nickname}: not in the top 50")
    parts.append(f"ends in {format_duration(race.ends_at - now)}")
    return " • ".join(parts)


def format_leaderboard(kind: str, board: Leaderboard, country: str | None, now: float) -> str:
    title = {
        "elo": "Elo LB",
        "phase": "Phase LB",
        "predicted": "Predicted Phase LB (Top 12)",
        "record": "Record LB",
    }[kind]
    period = f"Season {board.season}" if board.season else "All-time"
    parts = [f"{format_flag(country)} {period} {title}" if country else f"{period} {title}"]
    for place, entry in enumerate(board.entries[: 12 if kind in ("phase", "predicted") else 10], 1):
        flag = f"{format_flag(entry.country)} " if entry.country else ""
        value = format_precise_time(entry.value) if kind == "record" else entry.value
        parts.append(f"#{entry.rank or place} {flag}{entry.nickname} ({value})")
    if kind == "predicted" and board.phase_ends_at:
        parts.append(f"phase {board.phase} ends in {format_duration(board.phase_ends_at - now)}")
    return " • ".join(parts)


def format_season(season: int | None) -> str:
    return f"in season {season}" if season else "this season"


def format_versus(versus: Versus, season: int | None) -> str:
    (first, second), (first_wins, second_wins) = versus.nicknames, versus.wins
    games = format_count(versus.matches, "total game")
    return f"{first} {first_wins}-{second_wins} {second} • {games} played {format_season(season)}"


def format_by_seed(matches: list[Match], format_group: Callable[[list[Match]], str]) -> str:
    """Format matches grouped by seed type and then by bastion type, skipping types without matches."""
    sections = []
    for labels, attribute in ((SEED_LABELS, "seed_type"), (BASTION_LABELS, "bastion")):
        parts = []
        for seed, label in labels.items():
            if group := [match for match in matches if getattr(match, attribute) == seed]:
                parts.append(f"{label}: {format_group(group)}")
        if parts:
            sections.append(f" | {' • '.join(parts)}")
    return "".join(sections)


def average_time(matches: list[Match]) -> int:
    return sum(match.time_ms for match in matches) // len(matches)


def format_average_time(matches: list[Match]) -> str:
    tenths = round(average_time(matches) / 100)
    return f"{format_time(tenths * 100)}.{tenths % 10}"


def format_average(nickname: str, completions: list[Match], season: int | None = None) -> str:
    name = f"{nickname} Season {season}" if season else nickname
    overall = format_average_time(completions)
    groups = format_by_seed(completions, lambda matches: format_time(average_time(matches)))
    return f"{name} Overall Average: {overall} ({format_count(len(completions), 'completion')}){groups}"


def format_winrate(player: Player, matches: list[Match], season: int | None = None) -> str:
    def rate(decided: list[Match]) -> str:
        return f"{sum(match.won is True for match in decided) / len(decided):.1%}"

    name = f"{player.nickname} Season {season}" if season else player.nickname
    overall = f"{player.wins}/{player.losses} ({player.wins / (player.wins + player.losses):.1%})"
    groups = format_by_seed([match for match in matches if match.won is not None], rate)
    return f"{name} Overall Winrate: {overall}{groups}"


def format_today(player: Player, matches: list[Match]) -> str:
    """Show the recent form of a player who has played at least one match."""
    rank = f"#{player.rank} " if player.rank else ""
    parts = [f"{rank}{player.nickname} {TODAY_HOURS}h Ranked Stats"]
    if player.elo is None:
        parts.append("Elo: unranked")
    else:
        sides = [side for match in matches for side in match.players if side.nickname == player.nickname]
        parts.append(f"Elo: {player.elo} ({sum(side.elo_change or 0 for side in sides):+})")
    wins = sum(match.won is True for match in matches)
    losses = sum(match.won is False for match in matches)
    if wins + losses:
        parts.append(f"W/L {wins}/{losses} ({wins / (wins + losses):.1%})")
    if completions := [match for match in matches if match.won and not match.forfeited]:
        parts.append(f"{format_average_time(completions)} avg")
    forfeits = sum(match.won is False and match.forfeited for match in matches)
    parts.append(f"{forfeits / len(matches):.1%} FF Rate")
    return " • ".join(parts)


def format_match(match: Match, now: float, url: str) -> str:
    names = []
    changes = []
    for player in match.players:
        rank = f"#{player.rank} " if player.rank else ""
        elo = f" ({player.elo})" if player.elo is not None else ""
        names.append(f"{rank}{player.nickname}{elo}")
        if player.elo_change is not None:
            after = f" → {player.elo_after}" if player.elo_after is not None else ""
            changes.append(f"{player.nickname} {player.elo_change:+}{after}")
    finish = f"{'Forfeit' if match.forfeited else 'Finished'} at {format_time(match.time_ms)}"
    parts = [
        f"Ranked Match Stats ({format_ago(now - match.played_at)})",
        " VS ".join(names),
        f"Winner: {match.winner} ({finish})" if match.winner else f"Draw at {format_time(match.time_ms)}",
    ]
    if changes:
        parts.append(f"Elo Change: {' | '.join(changes)}")
    if match.seed_type and match.bastion:
        parts.append(f"Seed Type: {match.seed_type.replace('_', ' ')} -> {match.bastion}")
    parts.append(url)
    return " • ".join(parts)


def format_ago(seconds: float) -> str:
    """Format the time since an event, rounded to minutes below an hour and to hours above it."""
    seconds = max(0, int(seconds))
    minutes = (seconds + 30) // 60
    if minutes < 60:
        return f"{minutes}m ago"
    days, hours = divmod((seconds + 1800) // 3600, 24)
    if not days:
        return f"{hours}h ago"
    return f"{days}d {hours}h ago" if hours else f"{days}d ago"


def format_split_time(milliseconds: int) -> str:
    minutes, seconds = divmod(milliseconds // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def format_aa(title: str, stats: AAStats, url: str) -> str:
    parts = [f"{title}:"]
    for split, (count, average) in stats.splits.items():
        parts.append(f"{AA_SPLIT_LABELS[split]}: {count} ({format_split_time(average)} avg)")
    parts.append(url)
    return " • ".join(parts)


def format_session(nickname: str, session: Session, now: float, url: str) -> str:
    hours, minutes = divmod(session.active_seconds // 60, 60)
    ago = format_ago(now - session.last_run_at)
    parts = [f"{nickname} Session Stats ({hours}h{minutes:02}m, {ago}):"]
    for split, (count, average) in session.splits.items():
        details = f"{average} avg"
        if split == "nether":
            details += f", {session.nethers_per_hour:.2f} nph"
            if session.resets_per_enter:
                details += f", {session.resets_per_enter:.0f} rpe"
        parts.append(f"{SPLIT_LABELS[split]}: {count} ({details})")
    parts.append(url)
    return " • ".join(parts)


def format_nethers(nickname: str, session: Session, now: float) -> str:
    count, average = session.splits["nether"]
    ago = format_ago(now - session.last_run_at)
    return f"{nickname} Session Nethers ({ago}): {count} ({average} avg, {session.nethers_per_hour:.2f} nph)"


def format_run(title: str, run: Run, now: float, url: str) -> str:
    parts = [f"{title} ({format_ago(now - run.updated_at)}):"]
    parts += [f"{split.replace('_', ' ')}: {format_split_time(time_ms)}" for split, time_ms in run.splits.items()]
    parts.append(url)
    return " • ".join(parts)


def format_paceman_record(title: str, record: PacemanRecord, url: str) -> str:
    return f"{title}: {format_precise_time(record.time_ms)} by {record.nickname} • {url}"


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
            missing = "The streamer has no linked Minecraft account. They can link one with +link <nickname>."
        else:
            user_id = ctx.chatter.id
            missing = "You have no linked Minecraft account. Link one with +link <nickname>."
        uuid = await self.bot.storage.get_link(user_id)
        if uuid is None:
            await ctx.reply(missing)
        return uuid

    async def _get_linked_nickname(self, uuid: str) -> str | None:
        """Get the nickname of a linked account for a reply that also makes sense without it."""
        try:
            return await self.bot.api.get_nickname(uuid)
        except httpx2.HTTPError as error:
            LOGGER.error("Mojang request failed: %r", error)
            return None

    async def _get_account(self, ctx: commands.Context, nickname: str | None) -> tuple[str, str] | None:
        """Get the UUID and nickname of a given or linked Minecraft account, or tell the chat why there is none."""
        try:
            if nickname:
                account = await self.bot.api.get_account(nickname)
            else:
                uuid = await self._get_linked_uuid(ctx)
                if uuid is None:
                    return None
                name = await self.bot.api.get_nickname(uuid)
                account = (uuid, name) if name else None
        except httpx2.HTTPError as error:
            LOGGER.error("Mojang request failed: %r", error)
            await ctx.reply("Mojang services are not responding. Try again later. NotLikeThis")
            return None
        if account is None:
            await ctx.reply("I couldn't find the specified Minecraft account.")
        return account

    async def _reply_ranked_down(self, ctx: commands.Context, error: httpx2.HTTPError) -> None:
        LOGGER.error("MCSR Ranked request failed: %r", error)
        await ctx.reply("MCSR Ranked is not responding. Try again later. NotLikeThis")

    async def _reply_paceman_down(self, ctx: commands.Context, error: httpx2.HTTPError) -> None:
        LOGGER.error("PaceMan request failed: %r", error)
        await ctx.reply("PaceMan is not responding. Try again later. NotLikeThis")

    async def _get_paceman_name(self, ctx: commands.Context, nickname: str | None) -> str | None:
        """Get the given nickname or the linked one, or tell the chat why there is none."""
        if nickname:
            return nickname
        # Links store UUIDs, but PaceMan needs the current nickname.
        account = await self._get_account(ctx, None)
        return account[1] if account else None

    async def _get_session(self, ctx: commands.Context, nickname: str | None) -> tuple[str, Session] | None:
        """Get the nickname and last session of a given or linked player, or tell the chat why there is none."""
        name = await self._get_paceman_name(ctx, nickname)
        if name is None:
            return None
        try:
            session = await self.bot.api.get_session(name)
        except httpx2.HTTPError as error:
            await self._reply_paceman_down(ctx, error)
            return None
        if session is None:
            await ctx.reply(f"No session data found for {name}. FeelsDankMan")
            return None
        return name, session

    async def _show_run(
        self, ctx: commands.Context, nickname: str | None, title: str, get_run: Callable[[str], Awaitable[Run | None]]
    ) -> None:
        name = await self._get_paceman_name(ctx, nickname)
        if name is None:
            return
        try:
            run = await get_run(name)
        except httpx2.HTTPError as error:
            await self._reply_paceman_down(ctx, error)
            return
        if run is None:
            await ctx.reply(f"No {title.lower()} found for {name}. FeelsDankMan")
            return
        url = await self.bot.api.shorten(f"https://paceman.gg/stats/run/{run.id}/")
        await ctx.reply(format_run(f"{name} Last {title}", run, time.time(), url))

    async def _show_paceman_record(self, ctx: commands.Context, title: str, days: int) -> None:
        try:
            record = await self.bot.api.get_paceman_record(days)
        except httpx2.HTTPError as error:
            await self._reply_paceman_down(ctx, error)
            return
        if record is None:
            await ctx.reply("Nobody has finished a run on PaceMan in this period. FeelsDankMan")
            return
        url = await self.bot.api.shorten(f"https://paceman.gg/stats/run/{record.run_id}/")
        await ctx.reply(format_paceman_record(title, record, url))

    async def _get_player(
        self, ctx: commands.Context, nickname: str | None, season: int | None = None
    ) -> Player | None:
        """Get the Ranked profile of a given or linked player, or tell the chat why there is none."""
        identifier = nickname or await self._get_linked_uuid(ctx)
        if identifier is None:
            return None
        try:
            player = await self.bot.api.get_player(identifier, season)
        except httpx2.HTTPError as error:
            await self._reply_ranked_down(ctx, error)
            return None
        if player is None:
            await ctx.reply("That player has no MCSR Ranked profile. FeelsDankMan")
        return player

    async def _split_season(self, ctx: commands.Context, args: tuple[str, ...]) -> tuple[list[str], int | None] | None:
        """Separate nicknames from season:<number>, or tell the chat that the season is wrong."""
        nicknames: list[str] = []
        season = None
        for arg in args:
            if not arg.lower().startswith("season:"):
                nicknames.append(arg)
            elif match := re.fullmatch(r"season:([1-9][0-9]{0,2})", arg.lower()):
                season = int(match[1])
            else:
                await ctx.reply("Type the season as a number, for example season:12 Stare")
                return None
        return nicknames, season

    @commands.command(
        aliases=["ranked", "mcsr"],
        extras={
            "usage": "[nickname] [season:12]",
            "details": "Shows the current season unless you pick another one.",
        },
    )
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def elo(self, ctx: commands.Context, *args: str) -> None:
        """Show Ranked statistics of a player."""
        parsed = await self._split_season(ctx, args)
        if parsed is None:
            return
        nicknames, season = parsed
        player = await self._get_player(ctx, nicknames[0] if nicknames else None, season)
        if player is None:
            return
        if season and not player.matches:
            await ctx.reply(f"{player.nickname} has no ranked matches {format_season(season)}. FeelsDankMan")
            return
        url = await self.bot.api.shorten(f"https://mcsrranked.com/stats/{player.nickname}")
        await ctx.reply(format_elo(player, url, season))

    @commands.command(aliases=["weeklyrace"], extras={"details": "Only the best 50 players have a place."})
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def race(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the leader of the Weekly Race and the result of a player."""
        try:
            race = await self.bot.api.get_weekly_race()
        except httpx2.HTTPError as error:
            await self._reply_ranked_down(ctx, error)
            return
        if race is None or not race.entries:
            await ctx.reply("Nobody has finished this Weekly Race yet. FeelsDankMan")
            return
        # The leader is useful on its own, so a missing link is not an error here.
        uuid = None
        if nickname is None:
            uuid = await self.bot.storage.get_link(ctx.channel.id if ctx.prefix == "!" else ctx.chatter.id)
        place = None
        for number, entry in enumerate(race.entries, 1):
            if entry.nickname.lower() == nickname.lower() if nickname else entry.uuid == uuid:
                place = number
        if uuid and place is None:
            nickname = await self._get_linked_nickname(uuid)
        await ctx.reply(format_race(race, place, nickname, time.time()))

    @commands.command(
        aliases=["leaderboard", "rankedleaderboard", "rankedlb"],
        extras={
            "usage": "[phase|predicted|record] [country:us] [season:12]",
            "details": (
                "On its own it shows elo. Add `phase` for phase points, `predicted` for predicted phase "
                "points, or `record` for the fastest runs. A country works with all of them except `record`, "
                "and a season with all except `predicted`."
            ),
        },
    )
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def lb(self, ctx: commands.Context, *args: str) -> None:
        """Show the elo or phase points leaderboard of a season, or the fastest runs of all time or a season."""
        parsed = await self._split_season(ctx, args)
        if parsed is None:
            return
        words, season = {word.lower() for word in parsed[0]}, parsed[1]
        country = next((word.removeprefix("country:") for word in words if word.startswith("country:")), None)
        kinds = {word for word in words if not word.startswith("country:")}
        # "phase predicted" means the same as "predicted".
        kind = "predicted" if kinds == {"phase", "predicted"} else " ".join(kinds) or "elo"
        if (
            kind not in ("elo", "phase", "predicted", "record")
            or (kind == "record" and country)
            or (kind == "predicted" and season)
        ):
            await ctx.reply("Type +lb, +lb phase, +lb predicted or +lb record. You can filter by country or season.")
            return
        try:
            if kind == "record":
                board = await self.bot.api.get_record_leaderboard(season)
            elif kind == "elo":
                board = await self.bot.api.get_elo_leaderboard(country, season)
            else:
                board = await self.bot.api.get_phase_leaderboard(country, season, kind == "predicted")
        except httpx2.HTTPError as error:
            await self._reply_ranked_down(ctx, error)
            return
        if board is None and country:
            await ctx.reply(
                "I don't know that country. Type a correct two-letter country code, for example country:us Stare"
            )
        elif board is None or not board.entries:
            await ctx.reply("No data was found for this leaderboard. FeelsDankMan")
        else:
            await ctx.reply(format_leaderboard(kind, board, country, time.time()))

    async def _explain_no_versus(self, ctx: commands.Context, players: list[str], linked: bool) -> None:
        """Tell the chat which players have no Ranked profile. The first one is a UUID when it is a linked account."""
        try:
            profiles = [await self.bot.api.get_player(player) for player in players]
        except httpx2.HTTPError as error:
            await self._reply_ranked_down(ctx, error)
            return
        missing = [player for player, profile in zip(players, profiles, strict=True) if profile is None]
        if not missing:
            await ctx.reply("Give two different players with MCSR Ranked profiles. Stare")
            return
        if linked and profiles[0] is None:
            missing[0] = await self._get_linked_nickname(missing[0]) or "The linked account"
        verb = "has" if len(missing) == 1 else "have"
        await ctx.reply(f"{' and '.join(missing)} {verb} no MCSR Ranked profile. FeelsDankMan")

    @commands.command(
        aliases=["matchrecord"],
        extras={
            "usage": "<nickname> [nickname] [season:12]",
            "details": "Shows the current season unless you pick another one.",
        },
    )
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def record(self, ctx: commands.Context, *args: str) -> None:
        """Show the Ranked match record between two players, or between the linked account and a player."""
        parsed = await self._split_season(ctx, args)
        if parsed is None:
            return
        nicknames, season = list(parsed[0]), parsed[1]
        if len(nicknames) not in (1, 2):
            await ctx.reply("Type +record <nickname> [second nickname] [season:number].")
            return
        if len(nicknames) == 1:
            uuid = await self._get_linked_uuid(ctx)
            if uuid is None:
                return
            nicknames.insert(0, uuid)
        try:
            versus = await self.bot.api.get_versus(nicknames[0], nicknames[1], season)
        except httpx2.HTTPError as error:
            await self._reply_ranked_down(ctx, error)
            return
        if versus is None:
            await self._explain_no_versus(ctx, nicknames, linked=len(parsed[0]) == 1)
            return
        first, second = versus.nicknames
        if not versus.matches:
            await ctx.reply(f"{first} and {second} have not played each other {format_season(season)}. FeelsDankMan")
            return
        await ctx.reply(format_versus(versus, season))

    @commands.command(
        aliases=["avg"],
        extras={
            "usage": "[nickname] [season:12]",
            "details": "Shows the current season unless you pick another one.",
        },
    )
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def average(self, ctx: commands.Context, *args: str) -> None:
        """Show the average Ranked completion time of a player, overall and for each seed and bastion type."""
        parsed = await self._split_season(ctx, args)
        if parsed is None:
            return
        nicknames, season = parsed
        player = await self._get_player(ctx, nicknames[0] if nicknames else None, season)
        if player is None:
            return
        try:
            matches = await self.bot.api.get_season_matches(player.uuid, season)
        except httpx2.HTTPError as error:
            await self._reply_ranked_down(ctx, error)
            return
        completions = [match for match in matches if match.won and not match.forfeited]
        if not completions:
            await ctx.reply(f"{player.nickname} has no ranked completions {format_season(season)}. FeelsDankMan")
            return
        await ctx.reply(format_average(player.nickname, completions, season))

    @commands.command(
        aliases=["wl"],
        extras={
            "usage": "[nickname] [season:12]",
            "details": "Shows the current season unless you pick another one.",
        },
    )
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def winrate(self, ctx: commands.Context, *args: str) -> None:
        """Show the percentage of Ranked matches a player won, overall and for each seed and bastion type."""
        parsed = await self._split_season(ctx, args)
        if parsed is None:
            return
        nicknames, season = parsed
        player = await self._get_player(ctx, nicknames[0] if nicknames else None, season)
        if player is None:
            return
        if not player.wins + player.losses:
            await ctx.reply(f"{player.nickname} has no ranked wins or losses {format_season(season)}. FeelsDankMan")
            return
        try:
            matches = await self.bot.api.get_season_matches(player.uuid, season)
        except httpx2.HTTPError as error:
            await self._reply_ranked_down(ctx, error)
            return
        await ctx.reply(format_winrate(player, matches, season))

    @commands.command()
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def today(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the Ranked statistics of a player from the last 12 hours."""
        player = await self._get_player(ctx, nickname)
        if player is None:
            return
        try:
            matches = await self.bot.api.get_recent_matches(player.uuid, time.time() - TODAY_HOURS * 3600)
        except httpx2.HTTPError as error:
            await self._reply_ranked_down(ctx, error)
            return
        if not matches:
            await ctx.reply(
                f"{player.nickname} has not played any ranked matches in the last {TODAY_HOURS} hours. FeelsDankMan"
            )
            return
        await ctx.reply(format_today(player, matches))

    @commands.command(aliases=["rankedmatch"])
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def lastmatch(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the last Ranked match of a player."""
        player = await self._get_player(ctx, nickname)
        if player is None:
            return
        try:
            match = await self.bot.api.get_last_match(player.uuid)
        except httpx2.HTTPError as error:
            await self._reply_ranked_down(ctx, error)
            return
        if match is None:
            await ctx.reply(f"No ranked matches found for {player.nickname}. FeelsDankMan")
            return
        url = await self.bot.api.shorten(f"https://mcsrranked.com/stats/{player.nickname}/{match.id}")
        await ctx.reply(format_match(match, time.time(), url))

    @commands.command(extras={"details": "A break longer than 6 hours starts a new session."})
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def session(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the last PaceMan session of a player."""
        found = await self._get_session(ctx, nickname)
        if found is None:
            return
        name, session = found
        url = await self.bot.api.shorten(f"https://paceman.gg/stats/player/{quote(name, safe='')}")
        await ctx.reply(format_session(name, session, time.time(), url))

    @commands.command()
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def nethers(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the number of nethers in the last PaceMan session of a player."""
        found = await self._get_session(ctx, nickname)
        if found:
            await ctx.reply(format_nethers(*found, time.time()))

    @commands.command(aliases=["lastpace", "previouspace", "previousfort"])
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def lastfort(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the last PaceMan run of a player that entered the second structure."""
        await self._show_run(ctx, nickname, "Second Structure", self.bot.api.get_last_fort)

    @commands.command()
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def lastnether(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the last PaceMan run of a player that entered the nether."""
        await self._show_run(ctx, nickname, "Nether", self.bot.api.get_last_nether)

    @commands.command(aliases=["dailyrecord"])
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def daily(self, ctx: commands.Context) -> None:
        """Show the fastest PaceMan completion of the last 24 hours."""
        await self._show_paceman_record(ctx, "PaceMan Daily Record (last 24 hours)", 1)

    @commands.command(aliases=["weeklyrecord"])
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def weekly(self, ctx: commands.Context) -> None:
        """Show the fastest PaceMan completion of the last 7 days."""
        await self._show_paceman_record(ctx, "PaceMan Weekly Record (last 7 days)", 7)

    @commands.command(aliases=["monthlyrecord"])
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def monthly(self, ctx: commands.Context) -> None:
        """Show the fastest PaceMan completion of the last 30 days."""
        await self._show_paceman_record(ctx, "PaceMan Monthly Record (last 30 days)", 30)

    @commands.command()
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def aasession(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the last All Advancements session of a player."""
        account = await self._get_account(ctx, nickname)
        if account is None:
            return
        uuid, name = account
        try:
            stats = await self.bot.api.get_aa_session(uuid)
        except httpx2.HTTPError as error:
            LOGGER.error("PaceMan request failed: %r", error)
            await ctx.reply("PaceMan is not responding. Try again later. NotLikeThis")
            return
        if stats is None:
            await ctx.reply(f"No AA session data found for {name}. FeelsDankMan")
            return
        url = await self.bot.api.shorten(f"https://paceman.gg/stats/player/{name}/aa")
        ago = format_ago(time.time() - stats.last_run_at)
        await ctx.reply(format_aa(f"{name} AA Session Stats ({ago})", stats, url))

    @commands.command()
    @commands.cooldown(rate=1, per=1, key=commands.BucketType.channel)
    async def aa(self, ctx: commands.Context, nickname: str | None = None) -> None:
        """Show the All Advancements statistics of a player from the last 30 days."""
        account = await self._get_account(ctx, nickname)
        if account is None:
            return
        uuid, name = account
        try:
            stats = await self.bot.api.get_aa_stats(uuid, AA_DAYS)
        except httpx2.HTTPError as error:
            LOGGER.error("PaceMan request failed: %r", error)
            await ctx.reply("PaceMan is not responding. Try again later. NotLikeThis")
            return
        if stats is None:
            await ctx.reply(f"No AA data from the last {AA_DAYS} days found for {name}. FeelsDankMan")
            return
        url = await self.bot.api.shorten(f"https://paceman.gg/stats/player/{name}/aa")
        await ctx.reply(format_aa(f"{name} AA Stats (last {AA_DAYS} days)", stats, url))

    @commands.command(
        aliases=["linkaccount"],
        extras={
            "usage": "<nickname>",
            "details": "It replaces the account that was linked before.",
        },
    )
    @commands.cooldown(rate=1, per=5)
    async def link(self, ctx: commands.Context, *args: str) -> None:
        """Link a Minecraft account to your Twitch account."""
        # OshBot uses "+link mc <nickname>", so "mc" is accepted here too.
        nickname = next((arg for arg in args[:2] if arg.lower() != "mc"), None)
        if nickname is None:
            await ctx.reply("Type +link <Minecraft nickname>.")
            return
        account = await self._get_account(ctx, nickname)
        if account is None:
            return
        uuid, name = account
        await self.bot.storage.save_link(ctx.chatter.id, uuid)
        await ctx.reply(f"Successfully linked your Twitch account to Minecraft account: {name} EZ")

    @commands.command()
    @commands.cooldown(rate=1, per=5)
    async def unlink(self, ctx: commands.Context) -> None:
        """Remove the Minecraft account linked to your Twitch account."""
        if await self.bot.storage.get_link(ctx.chatter.id) is None:
            await ctx.reply("You have no linked Minecraft account.")
            return
        await self.bot.storage.remove_link(ctx.chatter.id)
        await ctx.reply("Successfully unlinked your Minecraft account.")
