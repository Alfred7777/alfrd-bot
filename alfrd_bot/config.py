import os
from dataclasses import dataclass, field

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    client_id: str
    client_secret: str = field(repr=False)
    bot_id: str


def load_config() -> Config:
    load_dotenv()
    names = ("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "TWITCH_BOT_ID")
    missing = [name for name in names if not os.getenv(name)]
    if missing:
        raise SystemExit(f"Missing settings in .env: {', '.join(missing)}")
    client_id, client_secret, bot_id = (os.environ[name] for name in names)
    return Config(client_id=client_id, client_secret=client_secret, bot_id=bot_id)
