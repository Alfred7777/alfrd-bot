import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from alfrd_bot.components.fun import BAD_BOT_REPLY, GOOD_BOT_REPLIES, FunCommands

BOT_ID = "1"


def test_good_and_bad_bot(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr("alfrd_bot.components.fun.time", SimpleNamespace(monotonic=lambda: clock.now))
    bot: Any = SimpleNamespace(own_id=BOT_ID, is_moderator=AsyncMock(return_value=True))
    fun: Any = FunCommands(bot)

    async def say(text: str, parent: str | None = BOT_ID, chatter: str = "3") -> str | None:
        """Return the answer of the bot and check that it is a reply to the message."""
        send = AsyncMock()
        payload: Any = SimpleNamespace(
            id="message",
            text=text,
            chatter=SimpleNamespace(id=chatter),
            broadcaster=SimpleNamespace(id="2", send_message=send),
            source_broadcaster=None,
            reply=SimpleNamespace(parent_user=SimpleNamespace(id=parent)) if parent else None,
        )
        await fun.event_message(payload)
        if not send.await_count:
            return None
        assert send.await_args is not None
        assert send.await_args.kwargs == {"sender": BOT_ID, "reply_to_message_id": "message"}
        return send.await_args.args[0]

    async def scenario() -> None:
        assert await say("good bot", parent=None) is None
        assert await say("@other good bot", parent="4") is None
        assert await say("@alfrdBot good bot", chatter=BOT_ID) is None
        assert await say("@alfrdBot not a good bot") is None
        assert await say("@alfrdBot good bottle") is None

        assert await say("@alfrdBot Good Bot!") in GOOD_BOT_REPLIES
        clock.now += 29
        assert await say("@alfrdBot bad bot") is None
        clock.now += 1
        assert await say("@alfrdBot bad bot") == BAD_BOT_REPLY

        clock.now += 30
        bot.is_moderator.return_value = False
        assert await say("@alfrdBot good bot") is None

    asyncio.run(scenario())
