import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from alfrd_bot.bot import Bot
from alfrd_bot.components.channels import ChannelCommands
from alfrd_bot.components.stats import StatsCommands
from alfrd_bot.config import Config
from alfrd_bot.storage import Storage

BOT_ID = "1"
STREAMER_ID = "2"


def make_context(channel_id: str) -> Any:
    return SimpleNamespace(
        prefix="+",
        command=SimpleNamespace(name="ping"),
        channel=SimpleNamespace(id=channel_id, send_message=AsyncMock()),
        chatter=SimpleNamespace(id=STREAMER_ID, name="streamer"),
        reply=AsyncMock(),
    )


def test_storage_survives_reopening(tmp_path: Path) -> None:
    async def scenario() -> None:
        path = str(tmp_path / "test.db")
        storage = await Storage.open(path)
        assert await storage.get_token() is None
        await storage.save_token("old", "old-refresh")
        await storage.save_token("new", "new-refresh")
        await storage.add_channel(STREAMER_ID)
        await storage.add_channel(STREAMER_ID)
        await storage.close()

        storage = await Storage.open(path)
        assert await storage.get_token() == ("new", "new-refresh")
        assert await storage.get_channels() == [STREAMER_ID]
        await storage.remove_channel(STREAMER_ID)
        assert await storage.get_channels() == []
        await storage.close()

    asyncio.run(scenario())


def test_join_and_leave_only_work_in_the_bots_chat(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        storage = await Storage.open(":memory:")
        api: Any = SimpleNamespace(find_by_twitch=AsyncMock(return_value=None))
        bot = Bot(Config(client_id="id", client_secret="secret", bot_id=BOT_ID), storage, api)
        subscribe = AsyncMock()
        monkeypatch.setattr(bot, "subscribe_websocket", subscribe)
        is_moderator = AsyncMock(return_value=True)
        monkeypatch.setattr(bot, "is_moderator", is_moderator)
        component: Any = ChannelCommands(bot)

        elsewhere = make_context("3")
        await component.join.callback(component, elsewhere)
        elsewhere.reply.assert_not_awaited()
        assert await storage.get_channels() == []

        ctx = make_context(BOT_ID)
        is_moderator.return_value = False
        await component.join.callback(component, ctx)
        subscribe.assert_not_awaited()
        assert await storage.get_channels() == []

        is_moderator.return_value = True
        await component.join.callback(component, ctx)
        assert subscribe.await_args is not None
        assert subscribe.await_args.args[0].condition == {"broadcaster_user_id": STREAMER_ID, "user_id": BOT_ID}
        assert await storage.get_channels() == [STREAMER_ID]

        await component.leave.callback(component, elsewhere)
        assert await storage.get_channels() == [STREAMER_ID]
        await component.leave.callback(component, ctx)
        assert await storage.get_channels() == []

        subscribe.side_effect = ValueError
        await component.join.callback(component, ctx)
        assert await storage.get_channels() == []
        await storage.close()

    asyncio.run(scenario())


def test_command_names_ignore_case() -> None:
    async def scenario() -> None:
        storage = await Storage.open(":memory:")
        api: Any = SimpleNamespace()
        bot = Bot(Config(client_id="id", client_secret="secret", bot_id=BOT_ID), storage, api)
        await bot.add_component(StatsCommands(bot))
        for text, name in (("elo", "elo"), ("ELO", "elo"), ("LastMatch", "lastmatch"), ("AVG", "average")):
            command = bot.get_command(text)
            assert command is not None
            assert command.name == name
        await storage.close()

    asyncio.run(scenario())


def test_commands_need_moderator_status(monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        storage = await Storage.open(":memory:")
        api: Any = SimpleNamespace(find_by_twitch=AsyncMock(return_value=None))
        bot = Bot(Config(client_id="id", client_secret="secret", bot_id=BOT_ID), storage, api)
        clock = SimpleNamespace(now=1000.0)
        monkeypatch.setattr("alfrd_bot.bot.time", SimpleNamespace(monotonic=lambda: clock.now))
        moderated: list[str] = []
        requests = 0

        async def fetch(**_: Any) -> AsyncIterator[Any]:
            nonlocal requests
            requests += 1
            for user_id in moderated:
                yield SimpleNamespace(id=user_id)

        monkeypatch.setattr(bot, "create_partialuser", lambda _: SimpleNamespace(fetch_moderated_channels=fetch))

        assert await bot.global_guard(make_context(BOT_ID))
        exclamation = make_context(BOT_ID)
        exclamation.prefix = "!"
        assert not await bot.global_guard(exclamation)
        exclamation.command.name = "elo"
        assert await bot.global_guard(exclamation)
        assert requests == 0

        ctx = make_context(STREAMER_ID)
        assert not await bot.global_guard(ctx)
        assert not await bot.global_guard(ctx)
        assert requests == 1
        ctx.channel.send_message.assert_awaited_once()
        assert ctx.channel.send_message.await_args.kwargs["token_for"] == BOT_ID

        moderated.append(STREAMER_ID)
        clock.now += 11
        assert await bot.global_guard(ctx)
        clock.now += 299
        assert await bot.global_guard(ctx)
        assert requests == 2

        moderated.clear()
        clock.now += 2
        assert not await bot.global_guard(ctx)
        assert requests == 3
        await storage.close()

    asyncio.run(scenario())
