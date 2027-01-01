"""Reads songs with afconvert and afinfo, which come with macOS."""

import re
import subprocess
import wave
from pathlib import Path

from music_remix.platforms import SongError, too_long

CONVERT = ["/usr/bin/afconvert", "-f", "WAVE", "-d", "LEI24@44100", "-c", "2", "--src-complexity", "bats"]
INFO = ["/usr/bin/afinfo"]
TIMEOUT = 600
UNREADABLE = (
    "This file could not be read as a song. It may be damaged, copy-protected or in a format this app "
    "does not support. WAV, AIFF, MP3, M4A and FLAC work."
)


class AfconvertReader:
    def convert(self, song: Path, wav: Path, max_seconds: float) -> None:
        info = run([*INFO, str(song)])
        length = re.search(r"estimated duration: ([\d.]+) sec", info)
        if not length:
            raise SongError(UNREADABLE)
        estimated = float(length[1])
        # An MP3 without a length in its header is only guessed at, so leave room for a wrong guess.
        guessed = re.search(r"File type ID:\s+MPG", info)
        if estimated > max_seconds * (3 if guessed else 1):
            raise too_long(max_seconds)
        run([*CONVERT, str(song), str(wav)])
        try:
            with wave.open(str(wav)) as file:
                seconds = file.getnframes() / file.getframerate()
        except (OSError, EOFError, wave.Error) as error:
            raise SongError(UNREADABLE) from error
        # FLAC and M4A say exactly how long they are. afconvert stops quietly where a damaged one breaks off.
        if "valid frames" in info and seconds < 0.98 * estimated:
            raise SongError("Part of this file is missing or damaged, so it was not split.")


def run(command: list[str]) -> str:
    try:
        result = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=TIMEOUT)
    except subprocess.TimeoutExpired as error:
        raise SongError("Reading this file took too long.") from error
    if result.returncode:
        raise SongError(UNREADABLE)
    return result.stdout
