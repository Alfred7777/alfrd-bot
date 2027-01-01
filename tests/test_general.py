import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from alfrd_bot.components.general import GeneralCommands, read_commit


def test_read_commit(tmp_path: Path) -> None:
    assert read_commit(tmp_path) is None
    (tmp_path / "HEAD").write_text("0123456789abcdef\n")
    assert read_commit(tmp_path) == "0123456"
    (tmp_path / "HEAD").write_text("ref: refs/heads/main\n")
    assert read_commit(tmp_path) is None
    (tmp_path / "packed-refs").write_text("# pack-refs\nabcdef0123 refs/heads/main\n")
    assert read_commit(tmp_path) == "abcdef0"
    (tmp_path / "refs" / "heads").mkdir(parents=True)
    (tmp_path / "refs" / "heads" / "main").write_text("fedcba9876\n")
    assert read_commit(tmp_path) == "fedcba9"


def test_ping(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr("alfrd_bot.components.general.time", SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr("alfrd_bot.components.general.read_commit", lambda _: "d4bdf9a")

    async def fetch_users(**_: Any) -> None:
        clock.now += 0.008

    bot: Any = SimpleNamespace(
        own_id="1",
        fetch_users=fetch_users,
        storage=SimpleNamespace(get_channels=AsyncMock(return_value=["2", "3"])),
    )
    general: Any = GeneralCommands(bot)
    clock.now += 2 * 3600
    ctx: Any = SimpleNamespace(reply=AsyncMock())
    asyncio.run(general.ping.callback(general, ctx))
    ctx.reply.assert_awaited_once_with("Pong! 🏓 8ms • 2h uptime • 2 channels • commit d4bdf9a")
