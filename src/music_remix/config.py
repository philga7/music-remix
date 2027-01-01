"""Settings from the command line, the environment and music-remix.toml, in that order."""

import argparse
import ipaddress
import math
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_FOLDER = Path("~/Library/Application Support/Music Remix")
DEFAULT_MINUTES = 20
CONFIG_FILE = "music-remix.toml"


class ConfigError(ValueError):
    """A setting the app refuses to start with."""


@dataclass(frozen=True)
class Settings:
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    folder: Path = DEFAULT_FOLDER
    max_minutes: float = DEFAULT_MINUTES
    setup: bool = False


def loopback_host(host: object) -> str:
    """Return the address to bind, or refuse. Names are not looked up, because DNS can point them anywhere."""
    if host == "localhost":
        return DEFAULT_HOST
    try:
        address = ipaddress.ip_address(str(host))
    except ValueError:
        address = None
    if address is None or not address.is_loopback:
        raise ConfigError(
            f"Refusing to start on {host!r}. Music Remix runs on this computer only; use {DEFAULT_HOST}."
        )
    return str(address)


def valid_port(port: object) -> int:
    try:
        number = int(str(port))
    except ValueError:
        number = 0
    if not 1 <= number <= 65535:
        raise ConfigError(f"Port must be a number from 1 to 65535, not {port!r}.")
    return number


def stems_folder(folder: object) -> Path:
    path = Path(folder).expanduser() if isinstance(folder, (str, Path)) else Path()
    if not path.is_absolute():
        raise ConfigError(f"The stems folder must be a full path or start with ~, not {folder!r}.")
    return path


def valid_minutes(minutes: object) -> float:
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or not 0 < minutes < math.inf:
        raise ConfigError(f"max_minutes must be a number above 0, not {minutes!r}.")
    return minutes


def load_settings(argv: Sequence[str] | None, *, env: Mapping[str, str], cwd: Path) -> Settings:
    parser = argparse.ArgumentParser(
        prog="music-remix", description="Remix your own songs, on this computer only."
    )
    parser.add_argument(
        "command", nargs="?", choices=["setup"], help="setup: download the model that splits songs, then stop"
    )
    parser.add_argument("--host", help=f"loopback address to listen on (default {DEFAULT_HOST})")
    parser.add_argument("--port", help=f"port to listen on (default {DEFAULT_PORT})")
    args = parser.parse_args(argv)

    path = cwd / CONFIG_FILE
    try:
        toml = tomllib.loads(path.read_text()) if path.exists() else {}
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{CONFIG_FILE} cannot be read: {error}") from error

    file, stems = toml.get("server", {}), toml.get("stems", {})
    # Every source is checked, so a wrong address is reported even when another source would win.
    hosts = [
        loopback_host(h) for h in (args.host, env.get("MUSIC_REMIX_HOST"), file.get("host")) if h is not None
    ]
    ports = [
        valid_port(p) for p in (args.port, env.get("MUSIC_REMIX_PORT"), file.get("port")) if p is not None
    ]
    return Settings(
        host=(hosts or [DEFAULT_HOST])[0],
        port=(ports or [DEFAULT_PORT])[0],
        folder=stems_folder(stems.get("folder", DEFAULT_FOLDER)),
        max_minutes=valid_minutes(stems.get("max_minutes", DEFAULT_MINUTES)),
        setup=args.command == "setup",
    )
