<div align="center">

# 🤖 alfrdBot

**Minecraft speedrun stats in your Twitch chat**

<a href="https://www.twitch.tv/alfrdbot"><img src="https://img.shields.io/badge/Add_to_your_channel-twitch.tv/alfrdbot-9146FF?style=for-the-badge&logo=twitch&logoColor=white" alt="Add to your channel: twitch.tv/alfrdbot" /></a>

![Python](https://img.shields.io/badge/Python_3.13-3776AB?style=for-the-badge&logo=python&logoColor=white)
![TwitchIO](https://img.shields.io/badge/TwitchIO_3-5b21b6?style=for-the-badge)
![uv](https://img.shields.io/badge/uv-DE5FE9?style=for-the-badge&logo=uv&logoColor=white)

</div>

alfrdBot is a chat bot that shows stats from [MCSR Ranked](https://mcsrranked.com) and [PaceMan](https://paceman.gg). Any streamer can add it to their channel.

## Adding the bot to your channel

1. Type `/mod alfrdBot` in your own chat.
2. Type `+join` in [the bot's chat](https://www.twitch.tv/alfrdbot).
3. The bot tries to find your Minecraft account and shows it in the reply. If it is wrong or missing, type `+link <nickname>`.

The bot must stay a moderator. If it loses that status, it stops answering commands and asks for it back.

To remove the bot, type `+leave` in its chat.

## Using commands

Stats commands work with two prefixes. The prefix decides whose stats you see when you don't give a nickname:

- `!elo` shows the streamer's account.
- `+elo` shows your own account. Link it first with `+link <nickname>`.
- `!elo <nickname>` and `+elo <nickname>` show any player.

## Stats commands

### MCSR Ranked

| Command                        | Other names                                    | What it shows                                                                      |
| ------------------------------ | ---------------------------------------------- | ---------------------------------------------------------------------------------- |
| `elo [nickname]`               | `ranked`, `mcsr`                               | Player stats                                                                       |
| `lastmatch [nickname]`         | `rankedmatch`                                  | The last match                                                                     |
| `today [nickname]`             |                                                | Stats from the last 12 hours                                                       |
| `average [nickname]`           | `avg`                                          | The average completion time, overall and for each seed and bastion type            |
| `winrate [nickname]`           | `wl`                                           | The percentage of matches won, overall and for each seed and bastion type          |
| `record <nickname> [nickname]` | `matchrecord`                                  | The match record between two players, or between the linked account and one player |
| `race [nickname]`              | `weeklyrace`                                   | The leader of the Weekly Race and the player's result, if it is in the top 50      |
| `lb`                           | `leaderboard`, `rankedleaderboard`, `rankedlb` | The top 10 players                                                                 |

`lb` has four leaderboards:

- `lb`: elo
- `lb phase`: phase points
- `lb predicted`: predicted phase points
- `lb record`: the fastest runs

Add `country:us` to limit a leaderboard to one country, except with `lb record`.

`elo`, `average`, `winrate`, `record` and `lb` show the current season, except `lb record`. Add `season:12` to choose a season, except with `lb predicted`.

For example: `!lb phase country:us season:12`.

### PaceMan

| Command                 | Other names                                | What it shows                                     |
| ----------------------- | ------------------------------------------ | ------------------------------------------------- |
| `session [nickname]`    |                                            | The last session                                  |
| `nethers [nickname]`    |                                            | Only the nethers from the last session            |
| `lastnether [nickname]` |                                            | The last run that entered the nether              |
| `lastfort [nickname]`   | `lastpace`, `previouspace`, `previousfort` | The last run that entered the second structure    |
| `daily`                 | `dailyrecord`                              | The fastest run of the last 24 hours              |
| `weekly`                | `weeklyrecord`                             | The fastest run of the last 7 days                |
| `monthly`               | `monthlyrecord`                            | The fastest run of the last 30 days               |
| `aa [nickname]`         |                                            | All Advancements stats from the last 30 days      |
| `aasession [nickname]`  |                                            | The last All Advancements session                 |

## Other commands

These work only with `+`.

| Command            | What it does                                                                     |
| ------------------ | -------------------------------------------------------------------------------- |
| `+link <nickname>` | Links a Minecraft account to your Twitch account                                 |
| `+unlink`          | Removes the linked account                                                       |
| `+help`            | Shows a link to the list of commands, also as `+commands` or `+docs`             |
| `+ping`            | Shows the response time of Twitch, uptime, number of channels and running commit |
