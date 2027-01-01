"""Settings from the command line, the environment and music-remix.toml, in that order."""

import argparse
import ipaddress
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
CONFIG_FILE = "music-remix.toml"


class ConfigError(ValueError):
    """A setting the app refuses to start with."""


@dataclass(frozen=True)
class Settings:
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT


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


def load_settings(argv: Sequence[str] | None, *, env: Mapping[str, str], cwd: Path) -> Settings:
    parser = argparse.ArgumentParser(
        prog="music-remix", description="Remix your own songs, on this computer only."
    )
    parser.add_argument("--host", help=f"loopback address to listen on (default {DEFAULT_HOST})")
    parser.add_argument("--port", help=f"port to listen on (default {DEFAULT_PORT})")
    args = parser.parse_args(argv)

    path = cwd / CONFIG_FILE
    try:
        file = tomllib.loads(path.read_text()).get("server", {}) if path.exists() else {}
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{CONFIG_FILE} cannot be read: {error}") from error

    # Every source is checked, so a wrong address is reported even when another source would win.
    hosts = [
        loopback_host(h) for h in (args.host, env.get("MUSIC_REMIX_HOST"), file.get("host")) if h is not None
    ]
    ports = [
        valid_port(p) for p in (args.port, env.get("MUSIC_REMIX_PORT"), file.get("port")) if p is not None
    ]
    return Settings(host=(hosts or [DEFAULT_HOST])[0], port=(ports or [DEFAULT_PORT])[0])
