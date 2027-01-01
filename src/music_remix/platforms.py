"""The two parts that depend on the computer: reading a song, and splitting it.

They pass files, not arrays, so nothing outside a platform's own folder needs its packages. To support another
platform, write a reader and an engine for it and return them from `tools_for`.
"""

import platform
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

STEMS = ("drums", "bass", "other", "vocals")
SETUP_COMMAND = "uv run music-remix setup"
UNSUPPORTED = "Splitting needs a Mac with Apple Silicon."


class SongError(Exception):
    """Something the person can act on. Its text is shown in the page, so it never holds a path."""


def too_long(max_seconds: float) -> SongError:
    return SongError(f"This song is longer than {max_seconds / 60:g} minutes, which is the limit.")


class Reader(Protocol):
    def convert(self, song: Path, wav: Path, max_seconds: float) -> None:
        """Write `song` to `wav` as 44.1 kHz stereo 24-bit, or raise SongError.

        `max_seconds` keeps a far too long song from filling the disk. The caller checks the exact length.
        """


class Engine(Protocol):
    def ready(self) -> bool:
        """Whether the model is on this computer. Called often, so it has to be quick."""

    def setup(self) -> None:
        """Download the model if it is missing or damaged, or raise SongError."""

    def split(self, wav: Path, folder: Path) -> None:
        """Write one WAV for each of STEMS into `folder`. Always called from the same thread."""


@dataclass(frozen=True)
class Tools:
    reader: Reader
    engine: Engine


def tools_for(folder: Path) -> Tools | None:
    """The parts for this computer, or None when it cannot split songs."""
    if sys.platform == "darwin" and platform.machine() == "arm64":
        from music_remix.macos.engine import DemucsEngine
        from music_remix.macos.reader import AfconvertReader

        return Tools(AfconvertReader(), DemucsEngine(folder / "model"))
    return None
