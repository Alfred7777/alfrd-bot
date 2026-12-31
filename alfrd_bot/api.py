import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

import httpx2

LOGGER = logging.getLogger(__name__)
RANKED_URL = "https://api.mcsrranked.com"
MOJANG_URL = "https://api.minecraftservices.com"
PACEMAN_URL = "https://paceman.gg/stats/api"
SPLITS = ("nether", "first_structure", "second_structure", "first_portal", "stronghold", "end", "finish")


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
    """A PaceMan session: runs from the last 24 hours without a break longer than 6 hours."""

    # Split name -> (number of runs that reached it, average time), only for splits that were reached.
    splits: dict[str, tuple[int, str]] = field(default_factory=dict)
    # Playing time without breaks; nethers_per_hour is counted from it.
    active_seconds: int = 0
    last_run_at: int = 0
    nethers_per_hour: float = 0
    resets_per_enter: float | None = None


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
        params_all = {"name": name, "hours": 24, "hoursBetween": 6, **params}
        response = await self._client.get(f"{PACEMAN_URL}/{endpoint}/", params=params_all)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    async def get_session(self, name: str) -> Session | None:
        """Get the current PaceMan session of a player by Minecraft nickname or Twitch name."""
        stats, nethers, runs = await asyncio.gather(
            self._get_paceman("getSessionStats", name),
            self._get_paceman("getNPH", name),
            self._get_paceman("getRecentRuns", name, limit=1),
        )
        if stats is None or nethers is None or runs is None:
            return None
        if not runs or not stats["nether"]["count"]:
            return Session()
        return Session(
            splits={split: (stats[split]["count"], stats[split]["avg"]) for split in SPLITS if stats[split]["count"]},
            active_seconds=(nethers["playtime"] + nethers["walltime"]) // 1000,
            last_run_at=runs[0]["realUpdated"],
            nethers_per_hour=nethers["rnph"],
            resets_per_enter=nethers["rpe"],
        )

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
