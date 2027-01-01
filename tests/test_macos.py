"""The real Mac parts, on generated audio and a tiny model with random weights. No downloads."""

import hashlib
import http.server
import math
import subprocess
import sys
import threading
import wave
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from music_remix.platforms import STEMS, SongError, tools_for
from tests.support.audio import tonal_loop

pytestmark = pytest.mark.mac

FORMATS = {
    "wav": ["-f", "WAVE", "-d", "LEI16"],
    "aiff": ["-f", "AIFF", "-d", "BEI16"],
    "m4a": ["-f", "m4af", "-d", "aac"],
    "flac": ["-f", "flac", "-d", "flac"],
    "48k.wav": ["-f", "WAVE", "-d", "LEI24@48000"],
}


def encode(source: Path, kind: str) -> Path:
    target = source.with_name(f"encoded.{kind}")
    subprocess.run(["/usr/bin/afconvert", *FORMATS[kind], str(source), str(target)], check=True)
    return target


@pytest.fixture
def loop(tmp_path: Path) -> Path:
    return tonal_loop(tmp_path / "loop.wav", key="A minor", bars=2)


@pytest.fixture
def reader() -> Any:
    from music_remix.macos.reader import AfconvertReader

    return AfconvertReader()


def samples(path: Path) -> Any:
    import numpy as np

    with wave.open(str(path)) as file:
        assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (2, 3, 44_100)
        raw = np.frombuffer(file.readframes(file.getnframes()), np.uint8).reshape(-1, 2, 3)
    low = raw[..., 0].astype(np.int32) | raw[..., 1].astype(np.int32) << 8
    return (low | raw[..., 2].astype(np.int8).astype(np.int32) << 16) / 2**23


@pytest.mark.parametrize("kind", FORMATS)
@pytest.mark.parametrize("named", [True, False])
def test_each_format_is_read_whatever_it_is_called(
    reader: Any, loop: Path, tmp_path: Path, kind: str, named: bool
) -> None:
    import numpy as np

    source = encode(loop, kind)
    if not named:
        source = source.rename(tmp_path / "song")
    reader.convert(source, tmp_path / "out.wav", 60)
    got = samples(tmp_path / "out.wav")
    with wave.open(str(loop)) as file:
        want = np.frombuffer(file.readframes(file.getnframes()), np.int16) / 2**15
    assert abs(len(got) - len(want)) <= 1
    length = min(len(got), len(want))
    assert np.array_equal(got[:, 0], got[:, 1]), "mono becomes the same sound on both sides"
    assert np.sqrt(np.mean((got[:length, 0] - want[:length]) ** 2)) < 0.02


def test_files_that_are_not_songs_get_a_plain_error(reader: Any, loop: Path, tmp_path: Path) -> None:
    flac = encode(loop, "flac").read_bytes()
    bad = {"notes.mp3": b"only text " * 500, "empty.wav": b"", "half.flac": flac[: len(flac) // 2]}
    for name, content in bad.items():
        (tmp_path / name).write_bytes(content)
        with pytest.raises(SongError) as error:
            reader.convert(tmp_path / name, tmp_path / "out.wav", 60)
        assert str(tmp_path) not in str(error.value)


def test_a_far_too_long_song_is_refused_before_it_fills_the_disk(
    reader: Any, loop: Path, tmp_path: Path
) -> None:
    with pytest.raises(SongError, match="longer than"):
        reader.convert(loop, tmp_path / "out.wav", 3)
    assert not (tmp_path / "out.wav").exists()


@pytest.fixture
def engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    from demucs_mlx import model_converter
    from demucs_mlx.mlx_htdemucs import HTDemucsMLX

    from music_remix.macos.engine import DemucsEngine

    model = HTDemucsMLX(list(STEMS), channels=8, bottom_channels=16, t_layers=1, t_heads=2, segment=2)
    monkeypatch.setattr(model_converter, "get_mlx_model", lambda name: model)
    return DemucsEngine(tmp_path / "model")


def test_a_tiny_model_makes_four_stereo_stems_of_the_right_length(
    engine: Any, reader: Any, loop: Path, tmp_path: Path
) -> None:
    reader.convert(loop, tmp_path / "song.wav", 60)
    folder = tmp_path / "stems"
    folder.mkdir()
    engine.split(tmp_path / "song.wav", folder)
    assert sorted(p.name for p in folder.iterdir()) == sorted(f"{stem}.wav" for stem in STEMS)
    length = len(samples(tmp_path / "song.wav"))
    for stem in STEMS:
        assert samples(folder / f"{stem}.wav").shape == (length, 2)
    assert not [name for name in sys.modules if name.startswith("mlx_audio_io")]


def test_stems_that_would_clip_are_all_scaled_by_the_same_amount(tmp_path: Path) -> None:
    import numpy as np

    from music_remix.macos.engine import write_stems

    wave_form = np.sin(np.arange(200_000) / 30, dtype=np.float32)
    loud = {stem: np.stack([wave_form * level, -wave_form * level]) for stem, level in
            zip(STEMS, (2.0, 1.0, 0.5, 0.25), strict=True)}  # fmt: skip
    write_stems(loud, tmp_path)
    peaks = [abs(samples(tmp_path / f"{stem}.wav")).max() for stem in STEMS]
    assert peaks == pytest.approx([1, 0.5, 0.25, 0.125], abs=1e-4)

    write_stems({stem: loud["other"] for stem in STEMS}, tmp_path)
    written = samples(tmp_path / "drums.wav")
    assert np.abs(written.T - loud["other"]).max() < 2**-22, "quiet stems are left alone"


def test_broken_numbers_from_the_model_are_an_error(tmp_path: Path) -> None:
    import numpy as np

    from music_remix.macos.engine import write_stems

    with pytest.raises(ValueError):
        write_stems({stem: np.full((2, 10), math.nan, np.float32) for stem in STEMS}, tmp_path)


class Site:
    """A local copy of the download site, holding small files that the downloader is told to expect."""

    def __init__(self) -> None:
        self.files = {"htdemucs.safetensors": b"pretend weights", "htdemucs_config.json": b"{}"}
        self.requests: list[str] = []


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    from demucs_mlx import hub

    site = Site()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            site.requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(site.files[self.path.strip("/")])

        def log_message(self, *_: object) -> None: ...

    expected = [hub.PublishedFile(len(c), hashlib.sha256(c).hexdigest()) for c in site.files.values()]
    monkeypatch.setitem(hub.PUBLISHED, "htdemucs", hub.PublishedModel(*expected))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("DEMUCS_MLX_HUB_URL", f"http://127.0.0.1:{server.server_port}")
    yield site
    server.shutdown()
    server.server_close()


def test_setup_downloads_once_and_repairs_a_damaged_file(tmp_path: Path, site: Site) -> None:
    from music_remix.macos.engine import DemucsEngine

    engine = DemucsEngine(tmp_path / "model")
    assert engine.ready() is False
    engine.setup()
    assert engine.ready() is True
    assert len(site.requests) == 2
    engine.setup()
    assert len(site.requests) == 2, "nothing to do the second time"
    (tmp_path / "model/htdemucs.safetensors").write_bytes(b"damaged weights")
    engine.setup()
    assert (tmp_path / "model/htdemucs.safetensors").read_bytes() == b"pretend weights"


def test_a_download_with_the_wrong_checksum_leaves_nothing(tmp_path: Path, site: Site) -> None:
    from music_remix.macos.engine import DemucsEngine

    site.files["htdemucs.safetensors"] = b"another weights"
    engine = DemucsEngine(tmp_path / "model")
    with pytest.raises(SongError):
        engine.setup()
    assert engine.ready() is False
    assert list((tmp_path / "model").iterdir()) == []


def test_splitting_never_downloads(tmp_path: Path, loop: Path, site: Site) -> None:
    from music_remix.macos.engine import DemucsEngine

    with pytest.raises(SongError, match="setup"):
        DemucsEngine(tmp_path / "model").split(loop, tmp_path)
    assert site.requests == []


def test_this_computer_gets_the_mac_parts(tmp_path: Path) -> None:
    tools = tools_for(tmp_path)
    assert tools is not None
    assert type(tools.reader).__module__ == "music_remix.macos.reader"
    assert type(tools.engine).__module__ == "music_remix.macos.engine"
