import logging
import time

import twitchio
from twitchio import eventsub
from twitchio.ext import commands

from alfrd_bot.api import StatsApi
from alfrd_bot.components.channels import ChannelCommands
from alfrd_bot.components.fun import FunCommands
from alfrd_bot.components.general import GeneralCommands
from alfrd_bot.components.stats import StatsCommands
from alfrd_bot.config import Config
from alfrd_bot.storage import Storage

LOGGER = logging.getLogger(__name__)
AUTH_URL = (
    "http://localhost:4343/oauth"
    "?scopes=user:read:chat%20user:write:chat%20user:bot%20user:read:moderated_channels&force_verify=true"
)
# How long, in seconds, the list of moderated channels is trusted for channels on it and not on it.
MODERATED_TTL = 300
NOT_MODERATED_TTL = 10
NOTICE_INTERVAL = 30
# Only these commands also work with "!"; other bots often use the rest, such as !join.
CHANNEL_COMMANDS = {
    "elo",
    "race",
    "lb",
    "record",
    "average",
    "winrate",
    "lastmatch",
    "today",
    "session",
    "nethers",
    "lastfort",
    "lastnether",
    "daily",
    "weekly",
    "monthly",
    "aa",
    "aasession",
}


class Bot(commands.Bot):
    def __init__(self, config: Config, storage: Storage, api: StatsApi) -> None:
        super().__init__(
            client_id=config.client_id,
            client_secret=config.client_secret,
            bot_id=config.bot_id,
            prefix=["+", "!"],
            case_insensitive=True,
        )
        self.own_id = config.bot_id
        self.storage = storage
        self.api = api
        self._moderated: set[str] = set()
        self._moderated_at = float("-inf")
        self._noticed_at: dict[str, float] = {}

    async def setup_hook(self) -> None:
        await self.add_component(GeneralCommands(self))
        await self.add_component(ChannelCommands(self))
        await self.add_component(StatsCommands(self))
        await self.add_component(FunCommands(self))

        saved = await self.storage.get_token()
        if saved is None:
            LOGGER.warning("Log in to Twitch as the bot account and open: %s", AUTH_URL)
            return
        try:
            await self.add_token(*saved)
        except twitchio.InvalidTokenException:
            # The exception text contains the token, so it must not be logged.
            LOGGER.error("The saved token was rejected. Log in as the bot account and open: %s", AUTH_URL)
            return
        await self.subscribe_all()

    async def event_oauth_authorized(self, payload: twitchio.authentication.UserTokenPayload) -> None:
        if payload.user_id != self.own_id:
            LOGGER.warning("Ignored an authorization from an account other than the bot")
            return
        await self.add_token(payload.access_token, payload.refresh_token)
        await self.storage.save_token(payload.access_token, payload.refresh_token)
        await self.subscribe_all()

    async def event_token_refreshed(self, payload: twitchio.TokenRefreshedPayload) -> None:
        if payload.user_id == self.own_id:
            await self.storage.save_token(payload.token, payload.refresh_token)

    async def event_command_error(self, payload: commands.CommandErrorPayload) -> None:
        # Commands of other bots, cooldowns and a missing moderator status are normal in chat, not errors.
        if isinstance(payload.exception, (commands.CommandNotFound, commands.GuardFailure)):
            return
        await super().event_command_error(payload)

    async def is_moderator(self, user_id: str) -> bool:
        """Check whether the bot moderates a channel, asking Twitch only when the saved list is too old."""
        ttl = MODERATED_TTL if user_id in self._moderated else NOT_MODERATED_TTL
        if time.monotonic() - self._moderated_at > ttl:
            channels = self.create_partialuser(self.own_id).fetch_moderated_channels(first=100)
            self._moderated = {channel.id async for channel in channels}
            self._moderated_at = time.monotonic()
        return user_id in self._moderated

    async def global_guard(self, ctx: commands.Context) -> bool:
        """Block every command in channels where the bot is not a moderator, and "!" for most commands."""
        if ctx.prefix == "!" and (ctx.command is None or ctx.command.name not in CHANNEL_COMMANDS):
            return False
        channel_id = ctx.channel.id
        if channel_id == self.own_id:
            return True
        try:
            if await self.is_moderator(channel_id):
                return True
        except twitchio.HTTPException as error:
            # A Twitch outage should not block channels that are set up correctly.
            LOGGER.error("Could not check the moderator status: %s", error)
            return True
        now = time.monotonic()
        if now - self._noticed_at.get(channel_id, float("-inf")) > NOTICE_INTERVAL:
            self._noticed_at[channel_id] = now
            # Replies normally use the app token, which Twitch rejects where the bot is not a moderator.
            await ctx.channel.send_message(
                "I need to be a moderator in this channel to answer commands.",
                sender=self.own_id,
                token_for=self.own_id,
            )
        return False

    def _subscription_id(self, user_id: str) -> str | None:
        for sub_id, sub in self.websocket_subscriptions().items():
            if sub.condition.get("broadcaster_user_id") == user_id:
                return sub_id
        return None

    async def _subscribe(self, user_id: str) -> None:
        if self._subscription_id(user_id) is None:
            await self.subscribe_websocket(
                eventsub.ChatMessageSubscription(broadcaster_user_id=user_id, user_id=self.own_id)
            )

    async def subscribe_all(self) -> None:
        """Listen to the bot's own chat and to every saved channel."""
        for user_id in [self.own_id, *await self.storage.get_channels()]:
            try:
                await self._subscribe(user_id)
            except (twitchio.HTTPException, ValueError) as error:
                LOGGER.error("Could not join channel %s: %s", user_id, error)

    async def join_channel(self, user_id: str) -> None:
        await self._subscribe(user_id)
        await self.storage.add_channel(user_id)

    async def leave_channel(self, user_id: str) -> None:
        await self.storage.remove_channel(user_id)
        sub_id = self._subscription_id(user_id)
        if sub_id is not None:
            await self.delete_websocket_subscription(sub_id, force=True)
