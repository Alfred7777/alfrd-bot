import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import httpx2
import pytest

from alfrd_bot.api import RUN_SPLITS, Session, StatsApi
from alfrd_bot.components.stats import StatsCommands, format_nethers

NOW = 1_798_800_000
LINK = "https://is.gd/abc"
RUN = {**dict.fromkeys(RUN_SPLITS), "id": 42, "nether": 82_651}
# The fortress was entered before the bastion.
FORT_RUN = {**RUN, "id": 41, "bastion": 133_761, "fortress": 110_761, "first_portal": 441_911}
RECORDS = {"1": ("VerityMcsr", 497_525), "7": ("TWsteve05", 473_352)}


def respond(request: httpx2.Request) -> httpx2.Response:
    endpoint, params = request.url.path.split("/")[-2], request.url.params
    if request.url.host == "is.gd":
        return httpx2.Response(200, text=LINK)
    if params.get("name") == "down":
        return httpx2.Response(500)
    if params.get("name") == "unknown":
        return httpx2.Response(404, json={"error": "Unknown user"})
    data: Any = []
    if endpoint == "getFastest":
        assert params["category"] == "finish"
        if record := RECORDS.get(params["days"]):
            data = [{"uuid": "uuid", "name": record[0], "value": record[1], "runId": 40}]
    elif endpoint == "getWorld":
        assert params["worldId"] == "41"
        data = {"data": {**FORT_RUN, "realUpdate": NOW - 7200}}
    elif params["name"] == "PlayerA":
        if endpoint == "getRecentRuns":
            data = [{**RUN, "realUpdated": NOW - 300}]
        else:
            assert endpoint == "getRecentTimestamps" and params["onlyFort"] == "true"
            data = [{"id": 41}]
    return httpx2.Response(200, json=data)


def test_run_and_record_commands(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("alfrd_bot.components.stats.time", SimpleNamespace(time=lambda: NOW))

    async def scenario() -> None:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond)) as client:
            bot: Any = SimpleNamespace(api=StatsApi(client))
            stats: Any = StatsCommands(bot)
            down = "PaceMan is not responding. Try again later. NotLikeThis"
            cases = [
                (
                    stats.lastfort,
                    ["PlayerA"],
                    (
                        "PlayerA Last Second Structure (2h ago): • nether: 1:22 • fortress: 1:50 • bastion: 2:13"
                        f" • first portal: 7:21 • {LINK}"
                    ),
                ),
                (stats.lastnether, ["PlayerA"], f"PlayerA Last Nether (5m ago): • nether: 1:22 • {LINK}"),
                (stats.lastfort, ["empty"], "No second structure found for empty. FeelsDankMan"),
                (stats.lastnether, ["unknown"], "No nether found for unknown. FeelsDankMan"),
                (stats.lastfort, ["down"], down),
                (stats.nethers, ["down"], down),
                (stats.nethers, ["unknown"], "No session data found for unknown. FeelsDankMan"),
                (stats.daily, [], f"PaceMan Daily Record (last 24 hours): 08:17.525 by VerityMcsr • {LINK}"),
                (stats.weekly, [], f"PaceMan Weekly Record (last 7 days): 07:53.352 by TWsteve05 • {LINK}"),
                (stats.monthly, [], "Nobody has finished a run on PaceMan in this period. FeelsDankMan"),
            ]
            for command, args, expected in cases:
                ctx: Any = SimpleNamespace(reply=AsyncMock())
                await command.callback(stats, ctx, *args)
                assert ctx.reply.await_args.args[0] == expected

    asyncio.run(scenario())


def test_format_nethers() -> None:
    session = Session({"nether": (17, "1:45")}, 10320, NOW - 3600, 5.93, None)
    assert format_nethers("Skaj1", session, NOW) == "Skaj1 Session Nethers (1h ago): 17 (1:45 avg, 5.93 nph)"
