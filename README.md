# alfrdBot

alfrdBot is a Twitch chat bot with Minecraft speedrun statistics. Any streamer can add it to their channel.

The bot is in early development: the statistics commands are not implemented yet.

## Commands

| Command | Where | What it does |
|---|---|---|
| `+join` | the bot's chat | Adds the bot to your channel, where it must be a moderator |
| `+leave` | the bot's chat | Removes the bot from your channel |
| `+ping` | any chat with the bot | Checks that the bot is running |

To add the bot, type `/mod alfrdBot` in your own chat, then `+join` in the bot's chat. If the bot loses its moderator status, it stops answering commands and asks for it back.

## Running the bot

You need [uv](https://docs.astral.sh/uv/) and a Twitch account for the bot.

1. Create an application in the [Twitch Developer Console](https://dev.twitch.tv/console) with the redirect URL `http://localhost:4343/oauth/callback`.
2. Copy `.env.example` to `.env` and fill it in.
3. Start the bot:

   ```
   uv run python -m alfrd_bot
   ```

4. On the first run, log in to Twitch as the bot account and open the link printed in the console. The token is saved in `alfrd-bot.db`, so you only do this once. Keep this file private.

## Development

```
uv run ruff check
uv run ruff format
uv run pyright
uv run pytest
```
