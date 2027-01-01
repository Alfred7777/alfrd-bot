"""Write commands.json, the list of commands for the website.

Run with: uv run python -m scripts.export_commands

Descriptions are the docstrings of the commands, and the rest comes from their extras. Example replies come from the
real commands, which get made-up statistics instead of the ones from MCSR Ranked and PaceMan.
"""

import asyncio
import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

from twitchio.ext import commands

from alfrd_bot.api import (
    AAStats,
    Leaderboard,
    Match,
    MatchPlayer,
    PacemanRecord,
    Player,
    RankedEntry,
    Run,
    Session,
    Versus,
    WeeklyRace,
)
from alfrd_bot.bot import CHANNEL_COMMANDS
from alfrd_bot.components import general
from alfrd_bot.components.channels import ChannelCommands
from alfrd_bot.components.general import GeneralCommands
from alfrd_bot.components.stats import BASTION_LABELS, SEED_LABELS, StatsCommands

OUTPUT = Path(__file__).parents[1] / "commands.json"
GROUPS = {
    "MCSR Ranked": ["elo", "today", "lastmatch", "average", "winrate", "record", "race", "lb"],
    "PaceMan": ["session", "nethers", "lastfort", "lastnether", "daily", "weekly", "monthly", "aa", "aasession"],
    "Your account": ["link", "unlink"],
    "The bot": ["join", "leave", "help", "ping"],
}
# Commands that need something after their name in the example
ARGUMENTS = {"link": ["Alfred7890"], "record": ["Skaj1"]}
HOUR = 3600
UUID = "uuid"
NAME = "Alfred7890"
# The author, people who agreed to be shown and made-up nicknames that nobody had on January 1, 2027
LEADERS = [
    (NAME, "pl"),
    ("gravelgary_", "us"),
    ("neosprout", "pl"),
    ("pearl_debt", "de"),
    ("nofortagain", None),
    ("Skaj1", "pl"),
    ("onemoreseed_", "ca"),
    ("lavabucketpls", "gb"),
    ("two_eye_portal", None),
    ("bedless_end", "fr"),
]


def make_match(number: int, now: float) -> Match:
    """Make up a match. The numbers only have to look random and stay the same every time."""
    won = number * 7 % 13 < 7
    change = 17 + number * 5 % 9
    return Match(
        id=number,
        players=[
            MatchPlayer(NAME, 1523, 312, change if won else -change, 1523),
            MatchPlayer("Skaj1", 1406, 419, -change if won else change, 1406),
        ],
        winner=NAME if won else "Skaj1",
        won=won,
        time_ms=560_000 + number * 79_193 % 300_000,
        forfeited=number % 7 == 3,
        seed_type=list(SEED_LABELS)[number % 5],
        bastion=list(BASTION_LABELS)[number % 4],
        played_at=int(now - 2.2 * HOUR),
    )


def make_api(now: float) -> Any:
    """Make up the answers of the statistics services."""
    matches = [make_match(number, now) for number in range(80)]
    completions = [match.time_ms for match in matches if match.won and not match.forfeited]
    wins = sum(match.won is True for match in matches)
    player = Player(
        uuid=UUID,
        nickname=NAME,
        twitch="alfred77",
        country="pl",
        elo=1523,
        rank=312,
        peak_elo=1580,
        wins=wins,
        losses=len(matches) - wins,
        matches=len(matches),
        forfeits=sum(match.forfeited and not match.won for match in matches),
        best_time_ms=min(completions),
        average_time_ms=sum(completions) // len(completions),
        phase_points=12,
    )
    session = Session(
        splits={
            "nether": (18, "3:24"),
            "first_structure": (9, "4:51"),
            "second_structure": (4, "8:12"),
            "first_portal": (2, "10:03"),
            "stronghold": (1, "12:40"),
        },
        active_seconds=2 * HOUR + 41 * 60,
        last_run_at=int(now - 2.2 * HOUR),
        nethers_per_hour=6.71,
        resets_per_enter=1840,
    )
    splits = {"nether": 198_000, "bastion": 232_000, "fortress": 461_000, "first_portal": 588_000}
    racers = [("Skaj1", 271_250), ("pearl_debt", 280_400), ("neosprout", 284_900), (NAME, 292_700)]
    return SimpleNamespace(
        shorten=AsyncMock(return_value="https://is.gd/example"),
        get_nickname=AsyncMock(return_value=NAME),
        get_account=AsyncMock(return_value=(UUID, NAME)),
        get_player=AsyncMock(return_value=player),
        get_recent_matches=AsyncMock(return_value=matches[:9]),
        get_last_match=AsyncMock(return_value=matches[0]),
        get_season_matches=AsyncMock(return_value=matches),
        get_versus=AsyncMock(return_value=Versus((NAME, "Skaj1"), (7, 5), 12)),
        get_weekly_race=AsyncMock(
            return_value=WeeklyRace(
                id=118,
                ends_at=int(now + 60.5 * HOUR),
                entries=[RankedEntry(UUID if name == NAME else name, name, None, value) for name, value in racers],
            )
        ),
        get_elo_leaderboard=AsyncMock(
            return_value=Leaderboard(
                season=12,
                entries=[
                    RankedEntry(name, name, country, 2310 - place * place - 23 * place, place)
                    for place, (name, country) in enumerate(LEADERS, 1)
                ],
            )
        ),
        get_session=AsyncMock(return_value=session),
        get_last_fort=AsyncMock(return_value=Run(1, splits, int(now - 2.2 * HOUR))),
        get_last_nether=AsyncMock(return_value=Run(2, {"nether": 187_000}, int(now - 2.2 * HOUR))),
        get_paceman_record=AsyncMock(
            side_effect=lambda days: PacemanRecord(3, NAME, {1: 642_310, 7: 571_870, 30: 536_120}[days])
        ),
        get_aa_stats=AsyncMock(
            return_value=AAStats(
                {
                    "nether": (14, 342_000),
                    "bastion": (13, 451_000),
                    "fortress": (11, 815_000),
                    "stronghold": (8, 1_512_000),
                    "end": (8, 1_604_000),
                    "elytra": (6, 2_105_000),
                    "credits": (2, 9_870_000),
                    "finish": (1, 11_521_000),
                },
                int(now - 2.2 * HOUR),
            )
        ),
        get_aa_session=AsyncMock(
            return_value=AAStats(
                {"nether": (3, 328_000), "bastion": (3, 440_000), "fortress": (2, 790_000)}, int(now - 2.2 * HOUR)
            )
        ),
    )


def find_commands() -> dict[str, tuple[type[commands.Component], commands.Command[Any, ...]]]:
    return {
        value.name: (component, value)
        for component in (StatsCommands, ChannelCommands, GeneralCommands)
        for value in vars(component).values()
        if isinstance(value, commands.Command)
    }


async def get_reply(component: type[commands.Component], command: commands.Command[Any, ...], prefix: str) -> str:
    """Run a command with made-up statistics and return what it says."""
    bot: Any = SimpleNamespace(
        own_id="bot",
        api=make_api(time.time()),
        storage=AsyncMock(**{"get_link.return_value": UUID, "get_channels.return_value": ["1"] * 12}),
        is_moderator=AsyncMock(return_value=True),
        join_channel=AsyncMock(),
        leave_channel=AsyncMock(),
        fetch_users=AsyncMock(),
    )
    ctx: Any = SimpleNamespace(
        prefix=prefix,
        channel=SimpleNamespace(id="bot" if component is ChannelCommands else "streamer"),
        chatter=SimpleNamespace(id="streamer", name="alfred77"),
        reply=AsyncMock(),
    )
    # The bot started at 0, and Twitch answered in 42 milliseconds.
    clock = SimpleNamespace(monotonic=iter([0, 274_320, 274_320.042, 274_320.042]).__next__)
    with patch.object(general, "time", clock), patch.object(general, "read_commit", lambda _: "c466f30"):
        owner: Any = component
        await command.callback(owner(bot), ctx, *ARGUMENTS.get(command.name, []))
    ctx.reply.assert_awaited_once()
    return ctx.reply.await_args.args[0]


async def export_commands() -> str:
    found = find_commands()
    groups = []
    for title, names in GROUPS.items():
        entries = []
        for name in names:
            component, command = found[name]
            prefix = "!" if name in CHANNEL_COMMANDS else "+"
            usage = command.extras.get("usage") or ("[nickname]" if "nickname" in command.parameters else "")
            entries.append(
                {
                    "name": name,
                    "syntax": f"{prefix}{name} {usage}".strip(),
                    "description": command.help,
                    "details": command.extras.get("details"),
                    "in_bot_chat": component is ChannelCommands,
                    "aliases": [f"{prefix}{alias}" for alias in command.aliases],
                    "example": " ".join([f"{prefix}{name}", *ARGUMENTS.get(name, [])]),
                    "reply": await get_reply(component, command, prefix),
                }
            )
        groups.append({"title": title, "commands": entries})
    return json.dumps(groups, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    OUTPUT.write_text(asyncio.run(export_commands()), encoding="utf-8", newline="\n")
