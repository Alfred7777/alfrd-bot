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
AA_SPLITS = ("nether", "bastion", "fortress", "stronghold", "end", "elytra", "credits", "finish")
# A longer break, in hours, starts a new session.
SESSION_BREAK = 6
# Longer than PaceMan exists, so the last session is found however old it is.
ALL_HOURS = 99999


@dataclass(frozen=True)
class Player:
    """A player's MCSR Ranked profile with statistics of the current season."""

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
class AAStats:
    """All Advancements runs of a player."""

    # Split name -> (number of runs that reached it, average time in milliseconds), only for reached splits.
    splits: dict[str, tuple[int, int]]
    last_run_at: int


def parse_player(data: dict[str, Any]) -> Player:
    season = data["statistics"]["season"]
    result = data["seasonResult"] or {}
    twitch = data["connections"].get("twitch")
    completions = season["completions"]["ranked"]
    return Player(
        uuid=data["uuid"],
        nickname=data["nickname"],
        twitch=twitch["id"].lower() if twitch else None,
        country=data["country"],
        elo=data["eloRate"],
        rank=data["eloRank"],
        peak_elo=result.get("highest"),
        wins=season["wins"]["ranked"] or 0,
        losses=season["loses"]["ranked"] or 0,
        matches=season["playedMatches"]["ranked"] or 0,
        forfeits=season["forfeits"]["ranked"] or 0,
        best_time_ms=season["bestTime"]["ranked"],
        average_time_ms=season["completionTime"]["ranked"] // completions if completions else None,
        phase_points=result["last"]["phasePoint"] if result else None,
    )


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

    async def get_player(self, identifier: str) -> Player | None:
        """Find a Ranked player by Minecraft nickname or UUID."""
        response = await self._client.get(f"{RANKED_URL}/users/{quote(identifier, safe='')}")
        # Ranked answers 400, not 404, when the player does not exist.
        if response.status_code in (400, 404):
            return None
        response.raise_for_status()
        return parse_player(response.json()["data"])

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

    async def _get_paceman(self, endpoint: str, name: str, **params: int) -> Any:
        response = await self._client.get(f"{PACEMAN_URL}/{endpoint}/", params={"name": name, **params})
        if response.status_code in (429, 503):
            # PaceMan limits simultaneous requests and asks to retry shortly.
            await asyncio.sleep(1)
            response = await self._client.get(f"{PACEMAN_URL}/{endpoint}/", params={"name": name, **params})
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    async def get_session(self, name: str) -> Session | None:
        """Get the last PaceMan session of a player by Minecraft nickname or Twitch name."""
        period = {"hours": ALL_HOURS, "hoursBetween": SESSION_BREAK}
        stats, nethers, runs = await asyncio.gather(
            self._get_paceman("getSessionStats", name, **period),
            self._get_paceman("getNPH", name, **period),
            self._get_paceman("getRecentRuns", name, limit=1, **period),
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
        paceman = await self._get_paceman("getSessionNethers", twitch)
        for identifier in (paceman["uuid"] if paceman else None, twitch):
            player = await self.get_player(identifier) if identifier else None
            if player and player.twitch in (None, twitch.lower()):
                return player
        return None
