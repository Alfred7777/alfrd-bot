# alfrdBot

alfrdBot is a Twitch chat bot with Minecraft speedrun statistics. Any streamer can add it to their channel.

Statistics come from [MCSR Ranked](https://mcsrranked.com) and [PaceMan](https://paceman.gg).

## Commands

| Command | Where | What it does |
|---|---|---|
| `+join` | the bot's chat | Adds the bot to your channel, where it must be a moderator, and tries to link your Minecraft account |
| `+leave` | the bot's chat | Removes the bot from your channel |
| `+elo [nickname]`, `!elo [nickname]` | any chat with the bot | Shows MCSR Ranked statistics |
| `+race [nickname]`, `!race [nickname]` | any chat with the bot | Shows the leader of the MCSR Ranked Weekly Race and the player's result, if it is in the top 50 |
| `+lb`, `!lb` | any chat with the bot | Shows the top 10 by elo. Add `phase` for phase points, `predicted` for predicted phase points or `record` for the fastest runs of all time. `country:us` limits it to one country, except with `record` |
| `+record <nickname> [nickname]`, `!record <nickname> [nickname]` | any chat with the bot | Shows the ranked match record between two players, or between the linked account and one player |
| `+average [nickname]`, `!average [nickname]` | any chat with the bot | Shows the average ranked completion time, overall and for each seed and bastion type |
| `+winrate [nickname]`, `!winrate [nickname]` | any chat with the bot | Shows the percentage of ranked matches won, overall and for each seed and bastion type |
| `+lastmatch [nickname]`, `!lastmatch [nickname]` | any chat with the bot | Shows the last ranked match |
| `+session [nickname]`, `!session [nickname]` | any chat with the bot | Shows the last PaceMan session |
| `+nethers [nickname]`, `!nethers [nickname]` | any chat with the bot | Shows only the nethers from the last PaceMan session |
| `+lastfort [nickname]`, `!lastfort [nickname]` | any chat with the bot | Shows the last PaceMan run that entered the second structure |
| `+lastnether [nickname]`, `!lastnether [nickname]` | any chat with the bot | Shows the last PaceMan run that entered the nether |
| `+daily`, `!daily` | any chat with the bot | Shows the fastest PaceMan run of the last 24 hours |
| `+weekly`, `!weekly` | any chat with the bot | Shows the fastest PaceMan run of the last 7 days |
| `+monthly`, `!monthly` | any chat with the bot | Shows the fastest PaceMan run of the last 30 days |
| `+aa [nickname]`, `!aa [nickname]` | any chat with the bot | Shows All Advancements statistics from the last 30 days |
| `+aasession [nickname]`, `!aasession [nickname]` | any chat with the bot | Shows the last All Advancements session |
| `+link <nickname>` | any chat with the bot | Links a Minecraft account to your Twitch account |
| `+unlink` | any chat with the bot | Removes the linked account |
| `+ping` | any chat with the bot | Shows the response time of Twitch, uptime, number of channels and running commit |

`lb`, `record`, `average` and `winrate` show the current season, except `lb record`. Add `season:12` to choose a season, except with `lb predicted`.

Some commands have other names: `elo` is also `ranked` and `mcsr`, `race` is `weeklyrace`, `lb` is `leaderboard`, `rankedleaderboard` and `rankedlb`, `record` is `matchrecord`, `average` is `avg`, `winrate` is `wl`, `lastmatch` is `rankedmatch`, `lastfort` is `lastpace`, `previouspace` and `previousfort`, and `daily`, `weekly` and `monthly` are `dailyrecord`, `weeklyrecord` and `monthlyrecord`.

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
