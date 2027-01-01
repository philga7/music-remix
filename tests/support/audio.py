"""Audio for tests, generated when a test asks for it and never committed.

Uses only the standard library. The same input always gives the same bytes.

    uv run python -m tests.support.audio --out "$(mktemp -d)"
"""

import argparse
import math
import sys
import tempfile
import wave
from array import array
from pathlib import Path

SAMPLE_RATE = 44_100
NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
KEYS = tuple(f"{note} {mode}" for note in NOTES for mode in ("major", "minor"))
ROOT = Path(__file__).resolve().parents[2]


def click_track(path: Path, *, bpm: float, bars: int = 4) -> Path:
    """Four clicks to the bar at exactly `bpm`, the first of each bar higher. Mono, 16-bit."""
    beats = bars * 4
    signal = [0.0] * round(beats * 60 / bpm * SAMPLE_RATE)
    for beat in range(beats):
        start = round(beat * 60 / bpm * SAMPLE_RATE)
        hz = 1600 if beat % 4 == 0 else 1000
        for i in range(SAMPLE_RATE // 50):  # 20 ms; a cosine, so it is loud from the first sample
            signal[start + i] = 0.8 * math.cos(2 * math.pi * hz * i / SAMPLE_RATE) * math.exp(-i / 200)
    return write(path, signal)


def tonal_loop(path: Path, *, key: str, bars: int = 2, bpm: float = 120) -> Path:
    """The tonic chord of `key`, such as "F# minor", struck on every beat. Mono, 16-bit."""
    if key not in KEYS:
        raise ValueError(f"unknown key {key!r}")
    note, mode = key.split()
    root = NOTES.index(note) - 21  # semitones from A4, in the octave from C3 to B3
    intervals = (0, 3 if mode == "minor" else 4, 7, 12)
    hertz = [440 * 2 ** ((root + interval) / 12) for interval in intervals]
    beat = round(60 / bpm * SAMPLE_RATE)
    signal = [
        sum(math.sin(2 * math.pi * hz * i / SAMPLE_RATE) for hz in hertz) * 0.2 * math.exp(-(i % beat) / beat)
        for i in range(bars * 4 * beat)
    ]
    return write(path, signal)


def write(path: Path, signal: list[float]) -> Path:
    if path.resolve().is_relative_to(ROOT):
        raise ValueError("test audio goes in a temp directory, never in the repository")
    samples = array("h", (round(max(-1.0, min(1.0, x)) * 32767) for x in signal))
    if sys.byteorder == "big":
        samples.byteswap()
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(samples.tobytes())
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the test audio to a folder, to listen to it.")
    parser.add_argument("--out", type=Path, default=None, help="default: a new temp directory")
    out = parser.parse_args().out or Path(tempfile.mkdtemp(prefix="music-remix-"))
    print(click_track(out / "click-120.wav", bpm=120))
    print(tonal_loop(out / "a-minor.wav", key="A minor"))


if __name__ == "__main__":
    main()
