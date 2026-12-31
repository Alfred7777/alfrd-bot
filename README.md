# alfrdBot

alfrdBot is a Twitch chat bot with Minecraft speedrun statistics. Any streamer can add it to their channel.

Statistics come from [MCSR Ranked](https://mcsrranked.com) and [PaceMan](https://paceman.gg).

## Commands

| Command | Where | What it does |
|---|---|---|
| `+join` | the bot's chat | Adds the bot to your channel, where it must be a moderator, and tries to link your Minecraft account |
| `+leave` | the bot's chat | Removes the bot from your channel |
| `+elo [nickname]`, `!elo [nickname]` | any chat with the bot | Shows MCSR Ranked statistics |
| `+session [nickname]`, `!session [nickname]` | any chat with the bot | Shows the last PaceMan session |
| `+aa [nickname]`, `!aa [nickname]` | any chat with the bot | Shows All Advancements statistics from the last 30 days |
| `+aasession [nickname]`, `!aasession [nickname]` | any chat with the bot | Shows the last All Advancements session |
| `+link <nickname>` | any chat with the bot | Links a Minecraft account to your Twitch account |
| `+unlink` | any chat with the bot | Removes the linked account |
| `+ping` | any chat with the bot | Checks that the bot is running |

Without a nickname, `!` commands show the streamer's account. `+` commands show the account of the person who typed them.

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
