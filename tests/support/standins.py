"""Stand-ins for the Mac-only reader and engine, so that the rest of the app is tested everywhere."""

import shutil
import threading
import wave
from collections.abc import Callable
from pathlib import Path

from music_remix.platforms import STEMS, SongError


def song(path: Path, *, seconds: float = 1) -> Path:
    """A silent WAV in the form a reader produces: 44.1 kHz, stereo, 24-bit."""
    with wave.open(str(path), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(3)
        file.setframerate(44_100)
        file.writeframes(bytes(round(seconds * 44_100) * 6))
    return path


class Reader:
    """Accepts only WAV files that are already in the right form."""

    def convert(self, song: Path, wav: Path, max_seconds: float) -> None:
        if song.read_bytes()[:4] != b"RIFF":
            raise SongError("This file could not be read as a song.")
        shutil.copy(song, wav)


class Engine:
    """Copies the song four times. `during` runs after the second stem is written."""

    def __init__(self, *, ready: bool = True, during: Callable[[], object] = lambda: None) -> None:
        self.is_ready = ready
        self.during = during
        self.threads: list[int] = []

    def ready(self) -> bool:
        return self.is_ready

    def setup(self) -> None:
        self.is_ready = True

    def split(self, wav: Path, folder: Path) -> None:
        self.threads.append(threading.get_ident())
        for number, stem in enumerate(STEMS):
            if number == 2:
                self.during()
            shutil.copy(wav, folder / f"{stem}.wav")
