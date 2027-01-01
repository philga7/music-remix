import math
import subprocess
import wave
from array import array
from pathlib import Path

import pytest

from tests.support.audio import KEYS, SAMPLE_RATE, click_track, tonal_loop

ROOT = Path(__file__).parents[1]


def samples(path: Path) -> array[int]:
    with wave.open(str(path)) as file:
        assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (1, 2, SAMPLE_RATE)
        return array("h", file.readframes(file.getnframes()))


def power(signal: array[int], hz: float) -> float:
    """Strength of one frequency (Goertzel)."""
    k = 2 * math.cos(2 * math.pi * hz / SAMPLE_RATE)
    a = b = 0.0
    for x in signal[: SAMPLE_RATE * 2]:
        a, b = x + k * a - b, a
    return a * a + b * b - k * a * b


def test_same_input_gives_the_same_bytes(tmp_path: Path) -> None:
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    assert click_track(a, bpm=123.5).read_bytes() == click_track(b, bpm=123.5).read_bytes()
    assert tonal_loop(a, key="F# minor").read_bytes() == tonal_loop(b, key="F# minor").read_bytes()


@pytest.mark.parametrize("bpm", [90, 120, 128.5])
def test_clicks_land_on_the_beat(tmp_path: Path, bpm: float) -> None:
    signal = samples(click_track(tmp_path / "c.wav", bpm=bpm, bars=2))
    onsets = [i for i in range(len(signal)) if signal[i] and not any(signal[max(0, i - 200) : i])]
    assert len(onsets) == 8
    for beat, onset in enumerate(onsets):
        assert abs(onset - beat * 60 / bpm * SAMPLE_RATE) <= 2
    assert len(signal) == round(8 * 60 / bpm * SAMPLE_RATE)


@pytest.mark.parametrize(
    ("key", "third", "wrong_third"), [("A minor", 261.63, 277.18), ("A major", 277.18, 261.63)]
)
def test_loop_is_in_its_key(tmp_path: Path, key: str, third: float, wrong_third: float) -> None:
    signal = samples(tonal_loop(tmp_path / "t.wav", key=key))
    assert power(signal, 220.0) > 100 * power(signal, 233.08)
    assert power(signal, third) > 100 * power(signal, wrong_third)


def test_all_24_keys_are_available() -> None:
    assert len(KEYS) == 24


def test_refuses_to_write_inside_the_repository() -> None:
    with pytest.raises(ValueError, match="temp"):
        click_track(ROOT / "tests/click.wav", bpm=120)


def test_no_audio_is_committed() -> None:
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True).stdout
    assert not [
        f
        for f in tracked.splitlines()
        if Path(f).suffix.lower() in {".wav", ".mp3", ".flac", ".aiff", ".ogg"}
    ]
