import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import httpx2
import pytest

from alfrd_bot.api import Match, MatchPlayer, StatsApi
from alfrd_bot.components.stats import StatsCommands, format_ago, format_count, format_duration, format_today
from alfrd_bot.storage import Storage

UUID = "uuid-a"
NOW = 1_798_800_000
NAMES = {UUID: "PlayerA", "uuid-b": "PlayerB"}
STATISTICS = ("wins", "loses", "playedMatches", "forfeits", "completions", "completionTime", "bestTime")


def user(uuid: str, **extra: Any) -> dict[str, Any]:
    return {"uuid": uuid, "nickname": NAMES.get(uuid, uuid), "country": "pl", **extra}


def match(match_id: int, winner: str | None, seed: str = "VILLAGE", forfeited: bool = False) -> dict[str, Any]:
    return {
        "id": match_id,
        "players": [user("uuid-b", eloRate=1500, eloRank=2), user(UUID, eloRate=None, eloRank=None)],
        "result": {"uuid": winner, "time": match_id * 1000},
        "forfeited": forfeited,
        "changes": [{"uuid": uuid, "change": change, "eloRate": 1500} for uuid, change in (("uuid-b", 7), (UUID, -7))],
        "seed": {"overworld": seed, "nether": "BRIDGE"},
        "date": NOW - 4019,
    }


# 102 matches, so there are two pages. The player finishes three of them.
MATCHES = [
    match(600, UUID),
    match(500, UUID, forfeited=True),
    match(400, "uuid-b"),
    *[match(300, None, forfeited=True)] * 97,
    match(200, UUID, "RUINED_PORTAL"),
    match(100, UUID),
]


new_season = False


def respond(request: httpx2.Request) -> httpx2.Response:
    path, params = request.url.path, request.url.params
    data: Any = None
    if path in (f"/users/{UUID}", "/users/PlayerA"):
        stats = {name: {"ranked": None} for name in STATISTICS}
        stats |= {"wins": {"ranked": 3}, "loses": {"ranked": 1}, "playedMatches": {"ranked": 5}}
        stats["forfeits"] = {"ranked": 1}
        if params.get("season") == "99":
            stats = {name: {"ranked": 0} for name in STATISTICS}
        # The main elo stays the current one when a season is given.
        result = {"last": {"eloRate": 1416, "eloRank": 1972, "phasePoint": 0}, "highest": 1517}
        data = user(
            UUID,
            eloRate=None,
            eloRank=None,
            connections={},
            statistics={"season": stats},
            seasonResult=result if params.get("season") == "12" else None,
        )
    elif path == f"/users/{UUID}/matches":
        assert params["type"] == "2"
        if params.get("season") != "99" and (params.get("season") or not new_season):
            start = 100 if params.get("before") else 0
            data = MATCHES[start : start + int(params["count"])]
        else:
            data = []
    elif path == f"/users/{UUID}/seasons":
        data = {"seasonResults": {"9": {}, "12": {}}}
    elif path == f"/users/{UUID}/versus/PlayerB":
        total = 0 if params.get("season") == "99" else 6
        results = {"total": total, UUID: total // 2, "uuid-b": total // 3}
        data = {"players": [user("uuid-b"), user(UUID)], "results": {"ranked": results}}
    elif path == "/weekly-race":
        places = [{"player": user(uuid), "time": 238_668} for uuid in ("uuid-b", UUID)]
        data = {"id": 118, "endsAt": NOW + 90_000, "leaderboard": places}
    elif path == "/record-leaderboard":
        data = [{"user": user("uuid-b"), "time": 381_290}] * 11
    elif path.endswith("leaderboard") and params.get("country") != "zz":
        season = int(params.get("season", 13))
        users = [
            user("uuid-b", seasonResult={"eloRate": elo, "eloRank": 5009 - elo, "phasePoint": 30}, predPhasePoint=50)
            for elo in (2000, 1900, 1900, *range(1800, 1790, -1))
        ]
        phase = {"season": season, "number": 1, "endsAt": NOW + 90_000}
        data = {"season": {"number": season}, "phase": phase, "users": users}
    return httpx2.Response(200, json={"data": data}) if data is not None else httpx2.Response(400)


def test_ranked_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("alfrd_bot.components.stats.time", SimpleNamespace(time=lambda: NOW))

    async def scenario() -> None:
        global new_season
        storage = await Storage.open(":memory:")
        await storage.save_link("streamer", UUID)
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            api: Any = StatsApi(client)
            api.shorten = AsyncMock(return_value="link")
            bot: Any = SimpleNamespace(storage=storage, api=api)
            stats: Any = StatsCommands(bot)

            async def run(text: str) -> str:
                name, *args = text[1:].split()
                ctx: Any = SimpleNamespace(
                    prefix=text[0],
                    channel=SimpleNamespace(id="streamer"),
                    chatter=SimpleNamespace(id="viewer"),
                    reply=AsyncMock(),
                )
                command = getattr(stats, name)
                await command.callback(stats, ctx, *args)
                ctx.reply.assert_awaited_once()
                return ctx.reply.await_args.args[0]

            leader = "Ranked Weekly Race #118 • Rank #1: 3:58.668 by PlayerB"
            end = "ends in 1d and 1h"
            assert await run("!race") == f"{leader} • PlayerA: 3:58.668 (#2) • {end}"
            assert await run("+race") == f"{leader} • {end}"
            assert await run("+race playerb") == f"{leader} • {end}"
            assert await run("+race other") == f"{leader} • other: not in the top 50 • {end}"
            await storage.save_link("viewer", "uuid-c")
            api.get_nickname = AsyncMock(return_value="PlayerC")
            assert await run("+race") == f"{leader} • PlayerC: not in the top 50 • {end}"
            assert await run("+record PlayerA") == "PlayerC has no MCSR Ranked profile. FeelsDankMan"
            assert await run("+record nobody") == "PlayerC and nobody have no MCSR Ranked profile. FeelsDankMan"
            api.get_nickname = AsyncMock(side_effect=httpx2.ConnectError("down"))
            assert await run("+race") == f"{leader} • {end}"
            await storage.remove_link("viewer")

            elo = await run("+lb country:PL")
            assert elo.startswith(
                "🇵🇱 Season 13 Elo LB • #3009 🇵🇱 PlayerB (2000) • #3109 🇵🇱 PlayerB (1900) • #3109 🇵🇱 PlayerB (1900) • #3209 "
            )
            assert elo.endswith("#3215 🇵🇱 PlayerB (1794)")
            assert (await run("+lb season:12")).startswith("Season 12 Elo LB • #3009 ")
            phase = await run("+lb phase season:12")
            assert phase == " • ".join(["Season 12 Phase LB", *[f"#{place} 🇵🇱 PlayerB (30)" for place in range(1, 13)]])
            for text in ("+lb predicted", "+lb phase predicted"):
                predicted = await run(text)
                assert predicted.startswith("Season 13 Predicted Phase LB (Top 12) • #1 🇵🇱 PlayerB (50) • #2 ")
                assert predicted.endswith("#12 🇵🇱 PlayerB (50) • phase 1 ends in 1d and 1h")
            assert (await run("+lb record")).startswith("All-time Record LB • #1 🇵🇱 PlayerB (6:21.290) • #2 ")
            assert (await run("+lb record season:12")).startswith("Season 12 Record LB • ")
            assert "don't know that country" in await run("+lb country:zz")
            for wrong in ("+lb record country:pl", "+lb predicted season:12", "+lb record phase", "+lb other"):
                assert (await run(wrong)).startswith("Type +lb")

            versus = "PlayerB 2-3 PlayerA • 6 total games played in season 12"
            assert await run("!record PlayerB season:12") == versus
            assert await run(f"+record {UUID} PlayerB SEASON:12") == versus
            assert (await run("!record PlayerB")).endswith(" • 6 total games played this season")
            assert (await run("+record PlayerB")).startswith("You have no linked")
            nothing = "PlayerB and PlayerA have not played each other in season 99. FeelsDankMan"
            assert await run("!record PlayerB season:99") == nothing
            assert await run("!record nobody") == "nobody has no MCSR Ranked profile. FeelsDankMan"
            assert (await run("!record PlayerA")).startswith("Give two different players")
            assert (await run("+record")).startswith("Type +record")

            season_elo = (
                "🇵🇱 PlayerA Season 12 Elo: 1416 (1517 Peak) • Emerald III (#1972) • W/L 3/1 (75.0%) • 5 Matches"
                " • 20.0% FF Rate • link"
            )
            for command in ("!elo season:12", "+elo PlayerA season:12", "!elo season:12 PlayerA"):
                assert await run(command) == season_elo
            assert (await run("!elo")).startswith("🇵🇱 PlayerA Elo: unranked • ")
            assert await run("!elo season:99") == "PlayerA has no ranked matches in season 99. FeelsDankMan"
            assert (await run("!elo season:x")).startswith("Type the season")

            assert await run("!average") == (
                "PlayerA Overall Average: 5:00.0 (3 completions) | VILLAGE: 5:50 • RP: 3:20 | BRIDGE: 5:00"
            )
            assert (await run("!average season:12")).startswith("PlayerA Season 12 Overall Average: 5:00.0 (3 ")
            assert (await run("!winrate")).startswith("PlayerA Overall Winrate: 3/1 (75.0%) | ")
            assert await run("!average season:99") == "PlayerA has no ranked completions in season 99. FeelsDankMan"
            for wrong in ("season:", "season:0", "season:x"):
                assert (await run(f"!average {wrong}")).startswith("Type the season")

            assert await run(f"+winrate {UUID} season:12") == (
                "PlayerA Season 12 Overall Winrate: 3/1 (75.0%) | VILLAGE: 75.0% • RP: 100.0% | BRIDGE: 80.0%"
            )
            assert await run("+winrate nobody") == "That player has no MCSR Ranked profile. FeelsDankMan"

            assert await run("!today") == (
                "PlayerA 12h Ranked Stats • Elo: unranked • W/L 4/1 (80.0%) • 5:00.0 avg • 0.0% FF Rate"
            )
            new_season = True
            nothing = "PlayerA has not played any ranked matches in the last 12 hours. FeelsDankMan"
            assert await run("!today") == nothing
            new_season = False
            recent = await api.get_recent_matches(UUID, NOW - 4019)
            assert len(recent) == len(MATCHES)
            assert await api.get_recent_matches(UUID, NOW - 4018) == []

            last = await run("!lastmatch")
            assert last == (
                "Ranked Match Stats (1h ago) • #2 PlayerB (1500) VS PlayerA • Winner: PlayerA"
                " (Finished at 10:00) • Elo Change: PlayerB +7 → 1507 | PlayerA -7 → 1493"
                " • Seed Type: VILLAGE -> BRIDGE • link"
            )
            new_season = True
            assert await run("!lastmatch") == last
            api.get_last_match = AsyncMock(return_value=None)
            assert await run("!lastmatch") == "No ranked matches found for PlayerA. FeelsDankMan"
        await storage.close()

    asyncio.run(scenario())


def test_format_duration() -> None:
    day = 86400
    assert format_duration(2 * day + 12 * 3600 + 26 * 60 + 5) == "2d, 12h, and 26m"
    assert format_duration(30 * day + 12 * 3600 + 26 * 60) == "1mo and 2h"
    assert format_duration(3600 + 6 * 60 + 59) == "1h, 6m, and 59s"
    assert format_duration(day - 1) == "23h, 59m, and 59s"
    assert format_duration(2 * day - 1) == "2d"
    assert format_duration(0) == "0s"


def test_format_today() -> None:
    def played(won: bool | None, change: int, forfeited: bool = False) -> Match:
        players = [MatchPlayer("PlayerA", 1801, 1, change, 1801), MatchPlayer("PlayerB", 1500, 2, -change, 1500)]
        return Match(1, players, None, won, 529_000, forfeited, None, None, NOW)

    player: Any = SimpleNamespace(nickname="PlayerA", rank=1, elo=1801)
    matches = [played(True, 20), played(True, 15, forfeited=True), played(False, -23, forfeited=True), played(None, -2)]
    assert format_today(player, matches) == (
        "#1 PlayerA 12h Ranked Stats • Elo: 1801 (+10) • W/L 2/1 (66.7%) • 8:49.0 avg • 25.0% FF Rate"
    )
    assert format_today(player, matches[3:]) == "#1 PlayerA 12h Ranked Stats • Elo: 1801 (-2) • 0.0% FF Rate"


def test_format_ago() -> None:
    minute, hour, day = 60, 3600, 86400
    assert format_ago(-5) == "0m ago"
    assert format_ago(5 * minute + 40) == "6m ago"
    assert format_ago(59 * minute + 40) == "1h ago"
    assert format_ago(hour + 20 * minute) == "1h ago"
    assert format_ago(12 * hour + 56 * minute) == "13h ago"
    assert format_ago(23 * hour + 40 * minute) == "1d ago"
    assert format_ago(day + 23 * hour + 10 * minute) == "1d 23h ago"
    assert format_ago(day + 23 * hour + 40 * minute) == "2d ago"
    assert format_ago(56 * day) == "56d ago"


def test_format_count() -> None:
    assert format_count(1, "total game") == "1 total game"
    assert format_count(0, "channel") == "0 channels"
    assert format_count(2, "channel") == "2 channels"
