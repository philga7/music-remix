import gzip
import hashlib
import io
import struct
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

from guards import content
from tests.conftest import commit, git
from tests.support.audio import click_track

MB = 1024 * 1024
MP3_FRAME = b"\xff\xfb\x90\x00" + bytes(413)  # MPEG-1 Layer III, 128 kbps, 44.1 kHz: 417 bytes
AAC_FRAME = b"\xff\xf1\x50\x80\x02\x1f\xfc" + bytes(9)  # ADTS, 16 bytes


def problems(repo: Path) -> list[str]:
    return content.check(repo, base="base")


def add(repo: Path, name: str, data: bytes) -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    commit(repo, f"add {name}")


def zipped(name: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, b"x")
    return buffer.getvalue()


def test_ordinary_files_pass(repo: Path) -> None:
    add(repo, "src/app.py", b"print('hi')\n")
    add(repo, "notes-utf16.txt", "plain notes".encode("utf-16"))
    add(repo, "pic.png", b"\x89PNG\r\n\x1a\n" + bytes(200))
    add(repo, "pic.webp", b"RIFF\x00\x00\x00\x00WEBPVP8 " + bytes(200))
    add(repo, "pic.avif", b"\x00\x00\x00\x1cftypavif" + bytes(200))
    add(repo, "docs.zip", zipped("readme.txt"))
    assert problems(repo) == []


@pytest.mark.parametrize("ext", "wav mp3 flac aiff aif m4a aac ogg opus wma WAV Mp3".split())
def test_audio_extension_is_rejected(repo: Path, ext: str) -> None:
    add(repo, f"sub dir/loop.{ext}", b"not even audio")
    assert any(f"loop.{ext}" in p and "audio" in p for p in problems(repo))


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(40), id="wav"),
        pytest.param(b"ID3\x04\x00\x00" + bytes(40), id="mp3-tagged"),
        pytest.param(MP3_FRAME * 4, id="mp3-bare"),
        pytest.param(bytes(100) + MP3_FRAME * 4, id="mp3-padded"),
        pytest.param(AAC_FRAME * 4, id="aac"),
        pytest.param(b"fLaC" + bytes(40), id="flac"),
        pytest.param(b"OggS" + bytes(40), id="ogg-opus"),
        pytest.param(b"FORM\x00\x00\x00\x20AIFF" + bytes(40), id="aiff"),
        pytest.param(b"FORM\x00\x00\x00\x20AIFC" + bytes(40), id="aifc"),
        pytest.param(b"\x00\x00\x00\x20ftypM4A " + bytes(40), id="m4a"),
        pytest.param(b"\x00\x00\x00\x20ftypmp42" + bytes(40), id="m4a-as-mp4"),
        pytest.param(bytes.fromhex("3026b2758e66cf11a6d900aa0062ce6c") + bytes(40), id="wma"),
        pytest.param(zipped("song.mp3"), id="audio-in-a-zip"),
    ],
)
def test_renamed_audio_is_rejected(repo: Path, data: bytes) -> None:
    add(repo, "notes.txt", data)
    assert any("notes.txt" in p and "audio" in p for p in problems(repo))


def test_generated_test_audio_renamed_is_rejected(repo: Path, tmp_path: Path) -> None:
    add(repo, "data.json", click_track(tmp_path / "click.wav", bpm=120).read_bytes())
    assert any("data.json" in p and "audio" in p for p in problems(repo))


@pytest.mark.parametrize("ext", "th pt pth safetensors npz ckpt bin".split())
def test_weight_extension_is_rejected(repo: Path, ext: str) -> None:
    add(repo, f"htdemucs.{ext}", b"x")
    assert any(f"htdemucs.{ext}" in p and "weights" in p for p in problems(repo))


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(zipped("archive/data.pkl"), id="pytorch"),
        pytest.param(zipped("layer.npy"), id="npz"),
        pytest.param(struct.pack("<Q", 64) + b'{"w":{"dtype":"F32"' + bytes(60), id="safetensors"),
        pytest.param(b"GGUF" + bytes(40), id="gguf"),
    ],
)
def test_renamed_weights_are_rejected(repo: Path, data: bytes) -> None:
    add(repo, "fixture.dat", data)
    assert any("fixture.dat" in p and "weights" in p for p in problems(repo))


def test_size_limit_is_one_megabyte(repo: Path) -> None:
    add(repo, "ok.txt", b"a" * MB)
    assert problems(repo) == []
    add(repo, "big.txt", b"a" * (MB + 1))
    assert any("big.txt" in p and "1 MB" in p for p in problems(repo))


def allow(repo: Path, path: str, data: bytes) -> None:
    (repo / "guards").mkdir(exist_ok=True)
    (repo / "guards/large-files.toml").write_text(
        f'[[file]]\npath = "{path}"\nsha256 = "{hashlib.sha256(data).hexdigest()}"\nreason = "test"\n'
    )


def test_allowlisted_image_passes_until_it_changes(repo: Path) -> None:
    image = b"\x89PNG\r\n\x1a\n" + bytes(MB)
    allow(repo, "big.png", image)
    add(repo, "big.png", image)
    assert problems(repo) == []
    add(repo, "big.png", image + b"!")
    assert any("big.png" in p for p in problems(repo))


def test_allowlist_covers_only_fonts_and_images_and_never_audio(repo: Path) -> None:
    dump = b"a" * (MB + 1)
    allow(repo, "dump.csv", dump)
    add(repo, "dump.csv", dump)
    assert any("dump.csv" in p for p in problems(repo))

    disguised = b"fLaC" + bytes(MB)
    allow(repo, "cover.png", disguised)
    add(repo, "cover.png", disguised)
    assert any("cover.png" in p and "audio" in p for p in problems(repo))


def test_audio_added_then_deleted_in_the_same_pull_request_is_rejected(repo: Path) -> None:
    add(repo, "oops.mp3", b"x")
    (repo / "oops.mp3").unlink()
    commit(repo, "remove it")
    assert any("oops.mp3" in p for p in problems(repo))


def test_audio_already_on_main_is_still_reported(repo: Path) -> None:
    add(repo, "old.wav", b"x")
    git(repo, "tag", "-f", "base")
    assert any("old.wav" in p for p in problems(repo))


def test_command_line_exit_codes(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert content.main(["--repo", str(repo), "--base", "base"]) == 0
    add(repo, "x.ogg", b"x")
    assert content.main(["--repo", str(repo), "--base", "base"]) == 1
    assert "x.ogg" in capsys.readouterr().out


def packed(name: str, data: bytes) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        info = tarfile.TarInfo(name)
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("name", "data"),
    [
        pytest.param("a.gz", gzip.compress(b"fLaC" + bytes(40)), id="gzip"),
        pytest.param("a.tar", packed("loop.wav", b"x"), id="tar-by-name"),
        pytest.param("a.tar", packed("loop.txt", b"fLaC" + bytes(40)), id="tar-by-contents"),
        pytest.param("a.tgz", gzip.compress(packed("loop.mp3", b"x")), id="tar-gzip"),
        pytest.param("a.7z", b"7z\xbc\xaf\x27\x1c" + bytes(40), id="unreadable-archive"),
    ],
)
def test_audio_in_archives_is_rejected(repo: Path, name: str, data: bytes) -> None:
    add(repo, name, data)
    assert problems(repo) != []


@pytest.mark.parametrize(
    "text", ["ID3 tags are", "MAC setup", "caffeine", "MThd is MIDI", "RIFF notes WAV", ".snd files"]
)
def test_prose_that_starts_like_audio_passes(repo: Path, text: str) -> None:
    add(repo, "notes.md", text.encode() + b" and more words\n")
    assert problems(repo) == []


def test_uncommitted_files_are_checked(repo: Path) -> None:
    (repo / "new.mp3").write_bytes(b"x")
    assert any("new.mp3" in p for p in problems(repo))


def test_changes_on_main_do_not_break_an_older_branch(repo: Path) -> None:
    """Only the files a commit adds or changes are checked in history, not everything it contains."""
    old = b"\x89PNG\r\n\x1a\n" + bytes(MB)
    allow(repo, "big.png", old)
    add(repo, "big.png", old)
    git(repo, "tag", "-f", "base")
    add(repo, "unrelated.txt", b"x")
    allow(repo, "big.png", old + b"new")
    add(repo, "big.png", old + b"new")
    assert problems(repo) == []


@pytest.mark.parametrize(
    "path", ["src/music_remix/library/scan.py", "web/src/library/List.svelte", "src/music_remix/stems/a.py"]
)
def test_gitignore_does_not_hide_source_code(path: str) -> None:
    root = Path(__file__).parents[1]
    assert subprocess.run(["git", "check-ignore", "-q", path], cwd=root).returncode == 1


@pytest.mark.parametrize(
    "path",
    [
        "stems/a.txt",
        "exports/a",
        "separated/a",
        "data/a",
        "library/a",
        "x/a.WAV",
        "htdemucs.th",
        ".env.local",
    ],
)
def test_gitignore_covers_local_files(path: str) -> None:
    root = Path(__file__).parents[1]
    assert subprocess.run(["git", "check-ignore", "-q", path], cwd=root).returncode == 0
