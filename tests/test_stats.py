import asyncio
from dataclasses import replace
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import httpx2
import pytest

from alfrd_bot.api import AA_SPLITS, AAStats, Player, Session, StatsApi, parse_player
from alfrd_bot.components.channels import ChannelCommands
from alfrd_bot.components.stats import StatsCommands, format_aa, format_ago, format_elo, format_session
from alfrd_bot.storage import Storage

PLAYER = Player(
    uuid="uuid-1",
    nickname="doogile",
    twitch="doogile",
    country="us",
    elo=2514,
    rank=13,
    peak_elo=2541,
    wins=359,
    losses=197,
    matches=568,
    forfeits=2,
    best_time_ms=329502,
    average_time_ms=547022,
    phase_points=134,
)

STATISTICS = ("wins", "loses", "playedMatches", "forfeits", "completions", "completionTime", "bestTime")


def ranked_user(uuid: str, nickname: str, twitch: str | None) -> dict[str, Any]:
    stats = {name: {"ranked": None, "casual": None} for name in STATISTICS}
    return {
        "uuid": uuid,
        "nickname": nickname,
        "country": None,
        "eloRate": None,
        "eloRank": None,
        "connections": {"twitch": {"id": twitch, "name": twitch}} if twitch else {},
        "statistics": {"season": stats},
        "seasonResult": None,
    }


def test_format_elo() -> None:
    assert format_elo(PLAYER, "link") == (
        "🇺🇸 doogile Elo: 2514 (2541 Peak) • Netherite (#13) • W/L 359/197 (64.6%) • 568 Matches"
        " • 5:29 pb (9:07 avg) • 0.4% FF Rate • 134 Phase Points • link"
    )
    assert "Elo: 2541 (Peak) • " in format_elo(replace(PLAYER, elo=2541), "link")
    for elo, rank in ((2000, "Netherite"), (1999, "Diamond III"), (1500, "Diamond I"), (0, "Coal I")):
        assert f" • {rank} (#13) • " in format_elo(replace(PLAYER, elo=elo), "link")
    assert format_elo(parse_player(ranked_user("uuid-2", "newbie", None)), "link") == "newbie Elo: unranked • link"


def test_format_session() -> None:
    assert [format_ago(s) for s in (59, 3600, 86399, 86400 * 56)] == ["0m ago", "1h ago", "23h ago", "56d ago"]
    session = Session({"nether": (17, "1:45"), "first_structure": (5, "2:43")}, 10320, 1000, 5.93, 2510.4)
    assert format_session("Skaj1", session, 1000 + 59 * 60, "short-link") == (
        "Skaj1 Session Stats (2h52m, 59m ago): • nethers: 17 (1:45 avg, 5.93 nph, 2510 rpe)"
        " • first structures: 5 (2:43 avg) • short-link"
    )
    assert "(2h52m, 1h ago)" in format_session("Skaj1", session, 1000 + 60 * 60, "")
    assert "rpe" not in format_session("Skaj1", replace(session, resets_per_enter=None), 1000, "")


def test_prefix_and_nickname_choose_the_player() -> None:
    async def scenario() -> None:
        storage = await Storage.open(":memory:")
        await storage.save_link("streamer", "streamer-uuid")
        await storage.save_link("linked", "linked-uuid")
        api = SimpleNamespace(
            get_player=AsyncMock(return_value=PLAYER),
            get_nickname=AsyncMock(side_effect=lambda uuid: f"nick-of-{uuid}"),
            shorten=AsyncMock(side_effect=lambda url: url),
            get_account=AsyncMock(side_effect=lambda nickname: (f"uuid-of-{nickname}", nickname)),
            get_session=AsyncMock(return_value=None),
            get_aa_session=AsyncMock(return_value=None),
            get_aa_stats=AsyncMock(return_value=None),
        )
        bot: Any = SimpleNamespace(storage=storage, api=api)
        stats: Any = StatsCommands(bot)

        cases = [
            ("!", "linked", None, "streamer-uuid"),
            ("+", "linked", None, "linked-uuid"),
            ("!", "viewer", None, "streamer-uuid"),
            ("!", "linked", "other", "other"),
            ("+", "linked", "other", "other"),
        ]
        for prefix, chatter, nickname, expected in cases:
            ctx: Any = SimpleNamespace(
                prefix=prefix,
                channel=SimpleNamespace(id="streamer"),
                chatter=SimpleNamespace(id=chatter),
                reply=AsyncMock(),
            )
            await stats.elo.callback(stats, ctx, nickname)
            api.get_player.assert_awaited_with(expected, None)
            await stats.session.callback(stats, ctx, nickname)
            api.get_session.assert_awaited_with(nickname or f"nick-of-{expected}")
            await stats.aasession.callback(stats, ctx, nickname)
            aa_uuid = f"uuid-of-{nickname}" if nickname else expected
            api.get_aa_session.assert_awaited_with(aa_uuid)
            await stats.aa.callback(stats, ctx, nickname)
            api.get_aa_stats.assert_awaited_with(aa_uuid, 30)

        for prefix, start in (("+", "You have no linked"), ("!", "The streamer has no linked")):
            ctx = SimpleNamespace(
                prefix=prefix,
                channel=SimpleNamespace(id="unlinked"),
                chatter=SimpleNamespace(id="viewer"),
                reply=AsyncMock(),
            )
            for command in (stats.elo, stats.session, stats.aa, stats.aasession):
                await command.callback(stats, ctx)
                assert ctx.reply.await_args.args[0].startswith(start)

        ctx = SimpleNamespace(reply=AsyncMock())
        api.shorten.reset_mock()
        for command, message in (
            (stats.session, "No session data found for nobody. FeelsDankMan"),
            (stats.aasession, "No AA session data found for nobody. FeelsDankMan"),
            (stats.aa, "No AA data from the last 30 days found for nobody. FeelsDankMan"),
        ):
            await command.callback(stats, ctx, "nobody")
            assert ctx.reply.await_args.args[0] == message
        api.shorten.assert_not_awaited()
        await storage.close()

    asyncio.run(scenario())


def test_aa_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    day = 24 * 3600 * 1000
    now = 100 * day
    monkeypatch.setattr("alfrd_bot.api.time", SimpleNamespace(time=lambda: now / 1000))
    # The last session has two runs on two pages; the third run is 7 hours older and the fourth is too old.
    ages = (2 * day, 2 * day + 5 * 3600_000, 2 * day + 12 * 3600_000, 31 * day)
    runs = [{**dict.fromkeys(AA_SPLITS), "id": 9 - i, "lastUpdated": now - age} for i, age in enumerate(ages)]
    for run, nether in zip(runs, (180_000, 200_000, 220_000, 1), strict=True):
        run["nether"] = nether
    runs[0]["finish"] = 7_754_000
    uuid = "0562802e736e47c581b2ef095e2ed067"

    def respond(request: httpx2.Request) -> httpx2.Response:
        params = request.url.params
        assert params["uuid"] == "0562802e-736e-47c5-81b2-ef095e2ed067"
        page = [run for run in runs if run["id"] < int(params.get("beforeId", 10))][:1]
        return httpx2.Response(200, json={"rows": page, "hasMore": page[0]["id"] > 6, "nextCursor": page[0]["id"]})

    async def scenario() -> None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            api = StatsApi(client)
            session = await api.get_aa_session(uuid)
            month = await api.get_aa_stats(uuid, 30)
            assert await api.get_aa_stats(uuid, 1) is None
        assert session is not None
        assert session == AAStats({"nether": (2, 190_000), "finish": (1, 7_754_000)}, (now - 2 * day) // 1000)
        assert month and month.splits["nether"] == (3, 200_000)
        assert format_aa("X AA Session Stats (2d ago)", session, "link") == (
            "X AA Session Stats (2d ago): • nethers: 2 (3:10 avg) • finishes: 1 (2:09:14 avg) • link"
        )

    asyncio.run(scenario())


def test_shorten_falls_back_to_the_full_link() -> None:
    requests = 0
    answer = httpx2.Response(502)

    def respond(_: httpx2.Request) -> httpx2.Response:
        nonlocal requests
        requests += 1
        return answer

    async def scenario() -> None:
        nonlocal answer
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            api = StatsApi(client)
            assert await api.shorten("full") == "full"
            answer = httpx2.Response(200, text="Error: rate limit exceeded")
            assert await api.shorten("full") == "full"
            answer = httpx2.Response(200, text="https://is.gd/abc")
            assert await api.shorten("full") == "https://is.gd/abc"
            assert await api.shorten("full") == "https://is.gd/abc"
        assert requests == 3

    asyncio.run(scenario())


def test_find_by_twitch() -> None:
    paceman = {"other_name": "uuid-a", "wrong": "uuid-b"}
    ranked = {
        "uuid-a": ranked_user("uuid-a", "PlayerA", "other_name"),
        "uuid-b": ranked_user("uuid-b", "PlayerB", "somebody_else"),
        "SameName": ranked_user("uuid-c", "SameName", None),
    }

    def respond(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "paceman.gg":
            uuid = paceman.get(request.url.params["name"])
            return httpx2.Response(200, json={"uuid": uuid}) if uuid else httpx2.Response(404)
        user = ranked.get(request.url.path.removeprefix("/users/"))
        return httpx2.Response(200, json={"data": user}) if user else httpx2.Response(400)

    async def scenario() -> None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            api = StatsApi(client)
            found = {name: await api.find_by_twitch(name) for name in ("other_name", "wrong", "SameName", "nobody")}
        assert {name: player and player.nickname for name, player in found.items()} == {
            "other_name": "PlayerA",
            "wrong": None,
            "SameName": "SameName",
            "nobody": None,
        }

    asyncio.run(scenario())


def test_join_links_the_detected_account_and_elo_uses_it() -> None:
    async def scenario() -> None:
        storage = await Storage.open(":memory:")
        api = SimpleNamespace(
            find_by_twitch=AsyncMock(return_value=None),
            get_player=AsyncMock(return_value=PLAYER),
            get_account=AsyncMock(return_value=("uuid-2", "newbie")),
            get_nickname=AsyncMock(return_value="newbie"),
            shorten=AsyncMock(return_value="link"),
        )
        bot: Any = SimpleNamespace(
            own_id="1",
            storage=storage,
            api=api,
            is_moderator=AsyncMock(return_value=True),
            join_channel=AsyncMock(),
        )
        channels: Any = ChannelCommands(bot)
        stats: Any = StatsCommands(bot)
        streamer = SimpleNamespace(id="2", name="streamer")
        join_ctx: Any = SimpleNamespace(channel=SimpleNamespace(id="1"), chatter=streamer, reply=AsyncMock())
        ctx: Any = SimpleNamespace(prefix="!", channel=streamer, chatter=streamer, reply=AsyncMock())

        await channels.join.callback(channels, join_ctx)
        assert "+link" in join_ctx.reply.await_args.args[0]
        await stats.elo.callback(stats, ctx)
        assert "no linked Minecraft account" in ctx.reply.await_args.args[0]

        api.find_by_twitch.return_value = PLAYER
        await channels.join.callback(channels, join_ctx)
        assert "Linked Minecraft account: doogile" in join_ctx.reply.await_args.args[0]
        await stats.elo.callback(stats, ctx)
        api.get_player.assert_awaited_with("uuid-1", None)
        assert ctx.reply.await_args.args[0].startswith("🇺🇸 doogile Elo: 2514")

        await stats.link.callback(stats, ctx, "newbie")
        assert await storage.get_link("2") == "uuid-2"
        await channels.join.callback(channels, join_ctx)
        assert "Linked Minecraft account: newbie" in join_ctx.reply.await_args.args[0]

        api.get_nickname.side_effect = httpx2.ConnectError("down")
        await channels.join.callback(channels, join_ctx)
        assert "can't check your Minecraft account" in join_ctx.reply.await_args.args[0]
        assert await storage.get_link("2") == "uuid-2"

        api.get_account.return_value = None
        await stats.link.callback(stats, ctx, "nobody")
        assert "couldn't find the specified Minecraft account" in ctx.reply.await_args.args[0]
        assert await storage.get_link("2") == "uuid-2"

        api.get_player.return_value = None
        await stats.elo.callback(stats, ctx)
        assert "no MCSR Ranked profile" in ctx.reply.await_args.args[0]

        api.get_player.side_effect = httpx2.ConnectError("down")
        await stats.elo.callback(stats, ctx)
        assert "not responding" in ctx.reply.await_args.args[0]

        await stats.unlink.callback(stats, ctx)
        ctx.reply.assert_awaited_with("Successfully unlinked your Minecraft account.")
        assert await storage.get_link("2") is None
        await stats.unlink.callback(stats, ctx)
        ctx.reply.assert_awaited_with("You have no linked Minecraft account.")
        await storage.close()

    asyncio.run(scenario())
