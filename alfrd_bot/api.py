import asyncio
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx2

LOGGER = logging.getLogger(__name__)
RANKED_URL = "https://api.mcsrranked.com"
MOJANG_URL = "https://api.minecraftservices.com"
PACEMAN_URL = "https://paceman.gg/stats/api"
SPLITS = ("nether", "first_structure", "second_structure", "first_portal", "stronghold", "end", "finish")
RUN_SPLITS = ("nether", "bastion", "fortress", "first_portal", "stronghold", "end", "finish")
AA_SPLITS = ("nether", "bastion", "fortress", "stronghold", "end", "elytra", "credits", "finish")
# A longer break, in hours, starts a new session.
SESSION_BREAK = 6
# Longer than PaceMan exists, so the last session is found however old it is.
ALL_HOURS = 99999


@dataclass(frozen=True)
class Player:
    """A player's MCSR Ranked profile with statistics of one season."""

    uuid: str
    nickname: str
    twitch: str | None
    country: str | None
    elo: int | None
    rank: int | None
    peak_elo: int | None
    wins: int
    losses: int
    matches: int
    forfeits: int
    best_time_ms: int | None
    average_time_ms: int | None
    phase_points: int | None


@dataclass(frozen=True)
class RankedEntry:
    """One place on a Ranked leaderboard. The value is elo, phase points or a time in milliseconds."""

    uuid: str
    nickname: str
    country: str | None
    value: int
    # The place among all countries, only on the elo leaderboard.
    rank: int | None = None


@dataclass(frozen=True)
class Leaderboard:
    """A Ranked leaderboard of one season, or of all time when the season is None."""

    season: int | None
    entries: list[RankedEntry]
    # Only on the phase points leaderboard of the current season.
    phase: int | None = None
    phase_ends_at: int | None = None


@dataclass(frozen=True)
class WeeklyRace:
    """The current Weekly Race with its best 50 players."""

    id: int
    ends_at: int
    entries: list[RankedEntry]


@dataclass(frozen=True)
class Versus:
    """Ranked matches between two players in one season."""

    nicknames: tuple[str, str]
    wins: tuple[int, int]
    matches: int


@dataclass(frozen=True)
class MatchPlayer:
    """A player of a Ranked match. The elo and rank are the current ones, not from the match."""

    nickname: str
    elo: int | None
    rank: int | None
    # Both are None in placement matches.
    elo_change: int | None
    elo_after: int | None


@dataclass(frozen=True)
class Match:
    """A Ranked match from the side of one player."""

    id: int
    players: list[MatchPlayer]
    # Both are None in a draw.
    winner: str | None
    won: bool | None
    time_ms: int
    forfeited: bool
    seed_type: str | None
    bastion: str | None
    played_at: int


@dataclass(frozen=True)
class Session:
    """The last PaceMan session of a player."""

    # Split name -> (number of runs that reached it, average time), only for splits that were reached.
    splits: dict[str, tuple[int, str]]
    # Playing time without breaks; nethers_per_hour is counted from it.
    active_seconds: int
    last_run_at: int
    nethers_per_hour: float
    resets_per_enter: float | None


@dataclass(frozen=True)
class Run:
    """One PaceMan run."""

    id: int
    # Split name -> in-game time in milliseconds, only for reached splits, in the order they were reached.
    splits: dict[str, int]
    updated_at: int


@dataclass(frozen=True)
class PacemanRecord:
    """The fastest PaceMan completion of some period."""

    run_id: int
    nickname: str
    time_ms: int


@dataclass(frozen=True)
class AAStats:
    """All Advancements runs of a player."""

    # Split name -> (number of runs that reached it, average time in milliseconds), only for reached splits.
    splits: dict[str, tuple[int, int]]
    last_run_at: int


def parse_player(data: dict[str, Any], season_result: bool = False) -> Player:
    """Parse a profile, with the current elo and rank or the ones from the result of its season."""
    season = data["statistics"]["season"]
    result = data["seasonResult"] or {}
    standing = result.get("last", {}) if season_result else data
    twitch = data["connections"].get("twitch")
    completions = season["completions"]["ranked"]
    return Player(
        uuid=data["uuid"],
        nickname=data["nickname"],
        twitch=twitch["id"].lower() if twitch else None,
        country=data["country"],
        elo=standing.get("eloRate"),
        rank=standing.get("eloRank"),
        peak_elo=result.get("highest"),
        wins=season["wins"]["ranked"] or 0,
        losses=season["loses"]["ranked"] or 0,
        matches=season["playedMatches"]["ranked"] or 0,
        forfeits=season["forfeits"]["ranked"] or 0,
        best_time_ms=season["bestTime"]["ranked"],
        average_time_ms=season["completionTime"]["ranked"] // completions if completions else None,
        phase_points=result["last"]["phasePoint"] if result else None,
    )


def parse_entry(user: dict[str, Any], value: int, rank: int | None = None) -> RankedEntry:
    return RankedEntry(user["uuid"], user["nickname"], user["country"], value, rank)


def parse_match_player(user: dict[str, Any], changes: list[dict[str, Any]]) -> MatchPlayer:
    change = next((change for change in changes if change["uuid"] == user["uuid"]), {})
    difference, before = change.get("change"), change.get("eloRate")
    return MatchPlayer(
        nickname=user["nickname"],
        elo=user["eloRate"],
        rank=user["eloRank"],
        elo_change=difference,
        # Ranked gives the elo from before the match.
        elo_after=before + difference if before is not None and difference is not None else None,
    )


def parse_match(data: dict[str, Any], uuid: str) -> Match:
    winner = data["result"]["uuid"]
    seed = data["seed"] or {}
    return Match(
        id=data["id"],
        players=[parse_match_player(user, data["changes"]) for user in data["players"]],
        winner=next((user["nickname"] for user in data["players"] if user["uuid"] == winner), None),
        won=winner == uuid if winner else None,
        time_ms=data["result"]["time"],
        forfeited=data["forfeited"],
        seed_type=seed.get("overworld"),
        bastion=seed.get("nether"),
        played_at=data["date"],
    )


def parse_run(data: dict[str, Any], updated_at: int) -> Run:
    reached = [(split, data[split]) for split in RUN_SPLITS if data[split] is not None]
    return Run(data["id"], dict(sorted(reached, key=lambda item: item[1])), updated_at)


def summarize_aa_runs(runs: list[dict[str, Any]]) -> AAStats | None:
    """Summarize runs ordered from the newest."""
    if not runs:
        return None
    splits = {}
    for split in AA_SPLITS:
        if times := [run[split] for run in runs if run[split] is not None]:
            splits[split] = (len(times), sum(times) // len(times))
    return AAStats(splits=splits, last_run_at=runs[0]["lastUpdated"] // 1000)


class StatsApi:
    """MCSR Ranked, PaceMan and Mojang requests. Methods raise httpx2.HTTPError when a service is down."""

    def __init__(self, client: httpx2.AsyncClient) -> None:
        self._client = client
        self._short_urls: dict[str, str] = {}

    async def _get_ranked(self, path: str, **params: str | int | None) -> Any:
        """Get data from Ranked, skipping parameters that are None. Without a season it is the current one."""
        used = {name: value for name, value in params.items() if value is not None}
        response = await self._client.get(f"{RANKED_URL}/{path}", params=used)
        # Ranked answers 400, not 404, when the player does not exist.
        if response.status_code in (400, 404):
            return None
        response.raise_for_status()
        return response.json()["data"]

    async def get_player(self, identifier: str, season: int | None = None) -> Player | None:
        """Find a Ranked player by Minecraft nickname or UUID."""
        data = await self._get_ranked(f"users/{quote(identifier, safe='')}", season=season)
        # Even with a season, the main elo and rank in a profile are the current ones.
        return parse_player(data, season_result=season is not None) if data else None

    async def get_elo_leaderboard(self, country: str | None, season: int | None) -> Leaderboard | None:
        """Get the best players by elo, or None when the country code is wrong."""
        data = await self._get_ranked("leaderboard", country=country, season=season)
        if data is None:
            return None
        entries = [
            parse_entry(user, user["seasonResult"]["eloRate"], user["seasonResult"]["eloRank"])
            for user in data["users"]
        ]
        return Leaderboard(data["season"]["number"], entries)

    async def get_phase_leaderboard(
        self, country: str | None, season: int | None, predicted: bool
    ) -> Leaderboard | None:
        """Get the best players by phase points, or None when the country code is wrong."""
        data = await self._get_ranked(
            "phase-leaderboard", country=country, season=season, predicted="true" if predicted else None
        )
        if data is None:
            return None
        entries = [
            parse_entry(user, user["predPhasePoint"] if predicted else user["seasonResult"]["phasePoint"])
            for user in data["users"]
        ]
        phase = data["phase"]
        return Leaderboard(phase["season"], entries, phase["number"], phase["endsAt"])

    async def get_record_leaderboard(self, season: int | None) -> Leaderboard | None:
        """Get the fastest runs of a season or of all time, or None when there are none.

        A player can be there more than once.
        """
        runs = await self._get_ranked("record-leaderboard", season=season)
        if not runs:
            return None
        return Leaderboard(season, [parse_entry(run["user"], run["time"]) for run in runs])

    async def get_weekly_race(self) -> WeeklyRace | None:
        """Get the current Weekly Race; Ranked does not share places below 50 until the race ends."""
        data = await self._get_ranked("weekly-race")
        if data is None:
            return None
        entries = [parse_entry(place["player"], place["time"]) for place in data["leaderboard"]]
        return WeeklyRace(data["id"], data["endsAt"], entries)

    async def get_versus(self, first: str, second: str, season: int | None) -> Versus | None:
        """Compare two players, or return None when one does not exist or both are the same."""
        path = f"users/{quote(first, safe='')}/versus/{quote(second, safe='')}"
        data = await self._get_ranked(path, season=season)
        if data is None:
            return None
        one, two = data["players"]
        results = data["results"]["ranked"]
        return Versus(
            nicknames=(one["nickname"], two["nickname"]),
            wins=(results[one["uuid"]], results[two["uuid"]]),
            matches=results["total"],
        )

    async def _get_matches(self, uuid: str, count: int, **params: int | None) -> list[dict[str, Any]]:
        path = f"users/{uuid}/matches"
        return await self._get_ranked(path, type=2, excludedecay="true", count=count, **params) or []

    async def get_last_match(self, uuid: str) -> Match | None:
        """Get the newest Ranked match of a player from the last season they played."""
        matches = await self._get_matches(uuid, 1)
        if not matches:
            data = await self._get_ranked(f"users/{uuid}/seasons")
            if data and data["seasonResults"]:
                matches = await self._get_matches(uuid, 1, season=max(map(int, data["seasonResults"])))
        return parse_match(matches[0], uuid) if matches else None

    async def get_season_matches(self, uuid: str, season: int | None) -> list[Match]:
        """Get all Ranked matches of a player in a season, loading pages when needed."""
        matches: list[Match] = []
        before = None
        while True:
            page = await self._get_matches(uuid, 100, season=season, before=before)
            matches += [parse_match(data, uuid) for data in page]
            if len(page) < 100:
                return matches
            before = page[-1]["id"]

    async def get_recent_matches(self, uuid: str, since: float) -> list[Match]:
        """Get the Ranked matches of a player from this season played since a Unix time, loading pages when needed."""
        matches: list[Match] = []
        before = None
        while True:
            page = await self._get_matches(uuid, 100, before=before)
            matches += [parse_match(data, uuid) for data in page if data["date"] >= since]
            if len(page) < 100 or page[-1]["date"] < since:
                return matches
            before = page[-1]["id"]

    async def get_account(self, nickname: str) -> tuple[str, str] | None:
        """Get the UUID and the exact nickname of a Minecraft account from Mojang."""
        response = await self._client.get(f"{MOJANG_URL}/minecraft/profile/lookup/name/{quote(nickname, safe='')}")
        # Mojang answers 400 when the text cannot be a nickname.
        if response.status_code in (400, 404):
            return None
        response.raise_for_status()
        data = response.json()
        return data["id"], data["name"]

    async def get_nickname(self, uuid: str) -> str | None:
        """Get the current Minecraft nickname from Mojang."""
        response = await self._client.get(f"{MOJANG_URL}/minecraft/profile/lookup/{uuid}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()["name"]

    async def _get_paceman(self, endpoint: str, **params: str | int) -> Any:
        response = await self._client.get(f"{PACEMAN_URL}/{endpoint}/", params=params)
        if response.status_code in (429, 503):
            # PaceMan limits simultaneous requests and asks to retry shortly.
            await asyncio.sleep(1)
            response = await self._client.get(f"{PACEMAN_URL}/{endpoint}/", params=params)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    async def get_session(self, name: str) -> Session | None:
        """Get the last PaceMan session of a player by Minecraft nickname or Twitch name."""
        period = {"hours": ALL_HOURS, "hoursBetween": SESSION_BREAK}
        stats, nethers, runs = await asyncio.gather(
            self._get_paceman("getSessionStats", name=name, **period),
            self._get_paceman("getNPH", name=name, **period),
            self._get_paceman("getRecentRuns", name=name, limit=1, **period),
        )
        if not stats or not nethers or not runs or not stats["nether"]["count"]:
            return None
        return Session(
            splits={split: (stats[split]["count"], stats[split]["avg"]) for split in SPLITS if stats[split]["count"]},
            active_seconds=(nethers["playtime"] + nethers["walltime"]) // 1000,
            last_run_at=runs[0]["realUpdated"],
            nethers_per_hour=nethers["rnph"],
            resets_per_enter=nethers["rpe"],
        )

    async def get_last_nether(self, name: str) -> Run | None:
        """Get the last run of a player by Minecraft nickname or Twitch name. Every PaceMan run enters the nether."""
        runs = await self._get_paceman("getRecentRuns", name=name, limit=1)
        return parse_run(runs[0], runs[0]["realUpdated"]) if runs else None

    async def get_last_fort(self, name: str) -> Run | None:
        """Get the last run of a player that entered both a bastion and a fortress."""
        # Despite its name, onlyFort skips runs without a bastion. This endpoint has no in-game times.
        runs = await self._get_paceman("getRecentTimestamps", name=name, limit=1, onlyFort="true")
        world = await self._get_paceman("getWorld", worldId=runs[0]["id"]) if runs else None
        return parse_run(world["data"], world["data"]["realUpdate"]) if world else None

    async def get_paceman_record(self, days: int) -> PacemanRecord | None:
        """Get the fastest completion of the last 1, 7 or 30 days; PaceMan supports no other periods."""
        runs = await self._get_paceman("getFastest", days=days, category="finish", limit=1)
        return PacemanRecord(runs[0]["runId"], runs[0]["name"], runs[0]["value"]) if runs else None

    async def _iter_aa_runs(self, uuid: str) -> AsyncIterator[dict[str, Any]]:
        """Iterate over the All Advancements runs of a player from the newest, loading pages when needed."""
        params: dict[str, str | int] = {"uuid": str(UUID(uuid)), "limit": 100}
        while True:
            response = await self._client.get(f"{PACEMAN_URL}/getAAPlayerRuns/", params=params)
            response.raise_for_status()
            page = response.json()
            for run in page["rows"]:
                yield run
            if not page["hasMore"]:
                return
            params["beforeId"] = page["nextCursor"]

    async def get_aa_session(self, uuid: str) -> AAStats | None:
        """Get the last All Advancements session of a player."""
        runs: list[dict[str, Any]] = []
        async for run in self._iter_aa_runs(uuid):
            if runs and runs[-1]["lastUpdated"] - run["lastUpdated"] > SESSION_BREAK * 3600 * 1000:
                break
            runs.append(run)
        return summarize_aa_runs(runs)

    async def get_aa_stats(self, uuid: str, days: int) -> AAStats | None:
        """Get the All Advancements statistics of a player from the last days."""
        since = (time.time() - days * 24 * 3600) * 1000
        runs: list[dict[str, Any]] = []
        async for run in self._iter_aa_runs(uuid):
            if run["lastUpdated"] < since:
                break
            runs.append(run)
        return summarize_aa_runs(runs)

    async def shorten(self, url: str) -> str:
        """Shorten a link with is.gd. When that fails, return the full link instead of raising."""
        if url not in self._short_urls:
            try:
                response = await self._client.get(
                    "https://is.gd/create.php", params={"format": "simple", "url": url}, timeout=3
                )
                response.raise_for_status()
            except httpx2.HTTPError as error:
                LOGGER.warning("Could not shorten a link: %r", error)
                return url
            if not response.text.startswith("https://is.gd/"):
                LOGGER.warning("Unexpected is.gd response: %.100s", response.text)
                return url
            self._short_urls[url] = response.text.strip()
        return self._short_urls[url]

    async def find_by_twitch(self, twitch: str) -> Player | None:
        """Guess the Minecraft account of a Twitch user: first from PaceMan, then by the same nickname."""
        paceman = await self._get_paceman("getSessionNethers", name=twitch)
        for identifier in (paceman["uuid"] if paceman else None, twitch):
            player = await self.get_player(identifier) if identifier else None
            if player and player.twitch in (None, twitch.lower()):
                return player
        return None
