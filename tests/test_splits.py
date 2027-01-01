import json
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from music_remix import server
from music_remix.config import ConfigError, load_settings
from music_remix.platforms import STEMS, Tools
from music_remix.server import create_app
from music_remix.splits import Splits
from tests.support.standins import Engine, Reader, song

ROOT = Path(__file__).parents[1]
APP = "http://127.0.0.1:8765"


class App:
    """The app with stand-ins for the Mac-only parts, and a folder of its own."""

    def __init__(self, folder: Path, engine: Engine | None = None, **options: Any) -> None:
        self.folder = folder / "data"
        self.engine = engine or Engine()
        self.splits = Splits(self.folder, options.pop("tools", Tools(Reader(), self.engine)), **options)
        self.client = TestClient(
            create_app(splits=self.splits), base_url=APP, client=("127.0.0.1", 50000), headers={"origin": APP}
        )

    def post(self, body: bytes, name: str = "Made Up Song.wav", **headers: str) -> Any:
        return self.client.post("/api/splits", content=body, headers={"x-song-name": quote(name), **headers})

    def state(self) -> Any:
        return self.client.get("/api/splits").json()

    def finish(self) -> Any:
        for _ in range(500):
            state = self.state()
            if not state["job"] or state["job"]["state"] in ("done", "failed"):
                return state
            time.sleep(0.01)
        raise AssertionError("the split never finished")

    def files(self) -> list[str]:
        """Every file in the app's folder, with generated ids replaced."""
        files = (p for p in self.folder.rglob("*") if p.is_file() and p.name != ".music-remix-lock")
        found = (p.relative_to(self.folder).as_posix() for p in files)
        return sorted(re.sub(r"[0-9a-f]{32}", "ID", path) for path in found)


@pytest.fixture
def app(tmp_path: Path) -> App:
    return App(tmp_path)


@pytest.fixture
def body(tmp_path: Path) -> bytes:
    return song(tmp_path / "song.wav").read_bytes()


@pytest.fixture
def gate() -> Iterator[threading.Event]:
    event = threading.Event()
    yield event
    event.set()


FINISHED = sorted(["splits/ID/split.json", *(f"splits/ID/{stem}.wav" for stem in STEMS)])


def test_a_song_becomes_four_stems_that_play(app: App, body: bytes) -> None:
    response = app.post(body)
    assert response.status_code == 202
    state = app.finish()
    assert state["job"]["state"] == "done"
    (split,) = state["splits"]
    assert split["id"] == response.json()["id"]
    assert split["name"] == "Made Up Song.wav"
    assert split["seconds"] == 1
    assert list(split["stems"]) == ["drums", "bass", "other", "vocals"]
    for url in split["stems"].values():
        stem = app.client.get(url)
        assert stem.headers["content-type"] in ("audio/wav", "audio/x-wav")
        assert stem.content == body
        part = app.client.get(url, headers={"range": "bytes=10-19"})  # how a player seeks
        assert (part.status_code, part.content) == (206, body[10:20])


def test_only_the_stems_and_the_name_are_kept(app: App, body: bytes) -> None:
    app.post(body)
    app.finish()
    assert app.files() == FINISHED


def test_file_names_never_reach_a_path_or_a_url(app: App, body: bytes) -> None:
    app.post(body, name="../../Ünusual/..\\Made Up\n.mp3")
    (split,) = app.finish()["splits"]
    assert split["name"] == "Made Up.mp3"
    assert app.files() == FINISHED
    assert all(re.fullmatch(r"/api/splits/[0-9a-f]{32}/[a-z]+\.wav", url) for url in split["stems"].values())


def test_one_song_at_a_time(tmp_path: Path, body: bytes, gate: threading.Event) -> None:
    app = App(tmp_path, Engine(during=gate.wait))
    first = app.post(body).json()["id"]
    second = app.post(body)
    assert second.status_code == 409
    assert "one song at a time" in second.json()["detail"].lower()
    job = app.state()["job"]
    assert (job["id"], job["state"], job["name"]) == (first, "splitting", "Made Up Song.wav")
    assert job["elapsed"] >= 0
    gate.set()
    assert len(app.finish()["splits"]) == 1
    assert app.post(body).status_code == 202
    assert len(app.finish()["splits"]) == 2
    assert len(set(app.engine.threads)) == 1


def test_a_second_song_is_refused_while_the_first_is_still_arriving(app: App, body: bytes) -> None:
    job = app.splits.begin("first.wav")
    assert app.state()["job"]["state"] == "uploading"
    assert app.post(body).status_code == 409
    app.splits.abandon(job)
    assert app.post(body).status_code == 202


def test_a_failed_split_leaves_nothing_and_the_next_one_works(tmp_path: Path, body: bytes) -> None:
    def explode() -> None:
        raise RuntimeError("private detail")

    engine = Engine(during=explode)
    app = App(tmp_path, engine)
    app.post(body)
    state = app.finish()
    assert state["job"]["state"] == "failed"
    assert state["job"]["error"] and "private detail" not in state["job"]["error"]
    assert state["splits"] == []
    assert app.files() == []
    engine.during = lambda: None
    app.post(body)
    assert app.finish()["job"]["state"] == "done"


def test_a_file_that_is_not_a_song_gets_a_plain_error(app: App) -> None:
    app.post(b"just some text", name="notes.mp3")
    job = app.finish()["job"]
    assert (job["state"], job["error"]) == ("failed", "This file could not be read as a song.")
    assert app.files() == []


def test_long_and_empty_songs_are_refused(tmp_path: Path) -> None:
    app = App(tmp_path, max_minutes=0.05)
    app.post(song(tmp_path / "long.wav", seconds=3.1).read_bytes())
    assert "longer than" in app.finish()["job"]["error"]
    app.post(song(tmp_path / "empty.wav", seconds=0).read_bytes())
    assert "no sound" in app.finish()["job"]["error"]
    app.post(song(tmp_path / "fits.wav", seconds=2.9).read_bytes())
    assert app.finish()["job"]["state"] == "done"


def test_a_song_the_disk_has_no_room_for_is_refused(
    app: App, body: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = shutil.disk_usage(app.folder.parent)
    free = 4 * len(body) + 500_000_000
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage._replace(free=free - 1))
    app.post(body)
    assert "room on the disk" in app.finish()["job"]["error"]
    assert app.files() == []
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage._replace(free=free))
    app.post(body)
    assert app.finish()["job"]["state"] == "done"


def test_an_upload_the_disk_has_no_room_for_is_refused_before_it_starts(
    app: App, body: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = shutil.disk_usage(app.folder.parent)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage._replace(free=500_000_000 + len(body) - 1))
    response = app.post(body)
    assert response.status_code == 507
    assert "room on the disk" in response.json()["detail"]
    assert app.state()["job"] is None


def test_a_read_that_fails_because_the_disk_is_full_says_so(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = shutil.disk_usage(app.folder.parent)
    frees = iter([usage.free, 1000])
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage._replace(free=next(frees, 1000)))
    app.post(b"not a song, but the disk is the real problem")
    assert "room on the disk" in app.finish()["job"]["error"]


def test_a_stems_folder_that_cannot_be_written_gets_a_plain_error(tmp_path: Path, body: bytes) -> None:
    (tmp_path / "data").write_text("a file where the folder should be")
    response = App(tmp_path).post(body)
    assert response.status_code == 507
    assert "stems folder" in response.json()["detail"]
    assert str(tmp_path) not in response.json()["detail"]


def test_an_upload_over_the_limit_is_refused(tmp_path: Path, body: bytes) -> None:
    app = App(tmp_path, max_bytes=len(body) - 1)
    assert app.post(body).status_code == 413

    def chunks() -> Iterator[bytes]:  # sent without a length, so only counting can catch it
        for start in range(0, len(body), 50_000):
            yield body[start : start + 50_000]

    response = app.client.post("/api/splits", content=chunks())
    assert response.status_code == 413
    assert app.files() == []
    assert app.state()["job"] is None


def test_an_interrupted_upload_frees_the_app_for_the_next_song(app: App, body: bytes) -> None:
    def chunks() -> Iterator[bytes]:
        yield body[:1000]
        raise ConnectionError("gone")

    with pytest.raises(ConnectionError):
        app.client.post("/api/splits", content=chunks())
    assert app.files() == []
    assert app.post(body).status_code == 202


def test_deleting_a_split_removes_its_files(app: App, body: bytes) -> None:
    app.post(body)
    (split,) = app.finish()["splits"]
    assert app.client.delete(f"/api/splits/{split['id']}").status_code == 204
    assert app.files() == []
    assert app.state()["splits"] == []
    assert app.client.get(split["stems"]["bass"]).status_code == 404
    assert app.client.delete(f"/api/splits/{split['id']}").status_code == 404


@pytest.mark.parametrize("path", ["..", "%2e%2e", "0" * 31, "0" * 33, "A" * 32, "0" * 31 + "%0a", "0" * 32])
def test_only_generated_ids_are_looked_up(app: App, body: bytes, path: str) -> None:
    app.post(body)
    app.finish()
    assert app.client.get(f"/api/splits/{path}/drums.wav").status_code in (404, 422)
    assert app.client.delete(f"/api/splits/{path}").status_code in (404, 405, 422)
    assert app.files() == FINISHED


def test_only_stems_are_served(app: App, body: bytes) -> None:
    split = app.post(body).json()["id"]
    app.finish()
    for name in ("split.json", "split.wav", "..%2fsplit.json", "guitar.wav"):
        assert app.client.get(f"/api/splits/{split}/{name}").status_code in (404, 422)


def test_earlier_splits_are_listed_newest_first_after_a_restart(tmp_path: Path, body: bytes) -> None:
    app = App(tmp_path)
    for name in ("one.wav", "two.wav"):
        app.post(body, name=name)
        app.finish()
    folder = app.folder / "splits" / ("0" * 32)
    folder.mkdir()
    (folder / "split.json").write_text("not json")
    (app.folder / "splits/.DS_Store").write_text("")
    again = App(tmp_path)
    assert [s["name"] for s in again.state()["splits"]] == ["two.wav", "one.wav"]
    assert again.state()["job"] is None


def test_leftovers_of_a_crash_are_deleted_at_the_next_start(tmp_path: Path) -> None:
    for name in ("a" * 32, "deleted-" + "b" * 32):
        left = tmp_path / "data/.music-remix-working" / name
        left.mkdir(parents=True)
        (left / "drums.wav").write_bytes(b"half")
    assert App(tmp_path).files() == []


def test_starting_never_deletes_what_the_app_did_not_make(tmp_path: Path) -> None:
    """The stems folder can be one that already holds someone's music."""
    for path in ("working/mine.wav", "splits/mine.wav", ".music-remix-working/mine/mine.wav"):
        (tmp_path / "data" / path).parent.mkdir(parents=True)
        (tmp_path / "data" / path).write_bytes(b"mine")
    assert len(App(tmp_path).files()) == 3


def test_a_second_copy_of_the_app_leaves_the_first_ones_split_alone(
    tmp_path: Path, body: bytes, gate: threading.Event
) -> None:
    first = App(tmp_path, Engine(during=gate.wait))
    first.post(body)
    second = App(tmp_path)
    refused = second.post(body)
    assert refused.status_code == 409
    assert "Another copy" in refused.json()["detail"]
    gate.set()
    assert first.finish()["job"]["state"] == "done"
    assert len(second.state()["splits"]) == 1


def test_deleting_twice_at_once_is_not_an_error(
    app: App, body: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.post(body)
    (split,) = app.finish()["splits"]
    monkeypatch.setattr(Path, "is_dir", lambda _: True)  # as the slower of two requests saw it
    assert app.splits.delete(split["id"]) is True
    assert app.splits.delete(split["id"]) is False


def test_an_interrupted_delete_leaves_no_half_split_in_the_list(
    app: App, body: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.post(body)
    (split,) = app.finish()["splits"]
    monkeypatch.setattr(shutil, "rmtree", lambda *_, **__: None)
    app.splits.delete(split["id"])
    assert app.state()["splits"] == []
    assert not list(app.splits.finished.iterdir())


def test_starting_the_app_creates_nothing(tmp_path: Path) -> None:
    app = App(tmp_path)
    assert app.state()["splits"] == []
    assert not app.folder.exists()


def test_without_weights_the_app_says_which_command_to_run(tmp_path: Path, body: bytes) -> None:
    app = App(tmp_path, Engine(ready=False))
    state = app.state()
    assert state["ready"] is False
    assert state["command"] == "uv run music-remix setup"
    response = app.post(body)
    assert response.status_code == 503
    assert "uv run music-remix setup" in response.json()["detail"]
    assert app.files() == []


def test_on_another_computer_the_app_says_splitting_needs_a_mac(tmp_path: Path, body: bytes) -> None:
    app = App(tmp_path, tools=None)
    state = app.state()
    assert (state["ready"], state["command"]) == (False, None)
    assert "Mac with Apple Silicon" in state["problem"]
    assert app.post(body).status_code == 503


@pytest.mark.parametrize(
    "origin",
    [None, "null", "https://evil.example", "http://127.0.0.1:9999", "https://127.0.0.1:8765",
     "http://localhost:8765", "http://127.0.0.1:8765.evil.example", "http://127.0.0.1"],
)  # fmt: skip
def test_another_website_cannot_change_anything(app: App, body: bytes, origin: str | None) -> None:
    app.post(body)
    (split,) = app.finish()["splits"]
    headers = {} if origin is None else {"origin": origin}
    client = TestClient(create_app(splits=app.splits), base_url=APP, client=("127.0.0.1", 50000))
    assert client.post("/api/splits", content=body, headers=headers).status_code == 403
    assert client.delete(f"/api/splits/{split['id']}", headers=headers).status_code == 403
    assert app.files() == FINISHED


def test_the_page_works_under_every_local_name(app: App, body: bytes) -> None:
    for host in ("localhost:8765", "[::1]:8765"):
        assert app.post(body, host=host, origin=f"http://{host}").status_code == 202
        app.finish()


def test_a_split_records_nothing_but_its_name_length_and_time(app: App, body: bytes) -> None:
    app.post(body)
    app.finish()
    (record,) = app.folder.rglob("split.json")
    assert set(json.loads(record.read_text())) == {"name", "seconds", "created"}


def settings(tmp_path: Path, *argv: str, toml: str = "") -> Any:
    (tmp_path / "music-remix.toml").write_text(toml)
    return load_settings(list(argv), env={}, cwd=tmp_path)


def test_stems_live_outside_the_repository_unless_the_settings_say_otherwise(tmp_path: Path) -> None:
    default = settings(tmp_path)
    assert default.folder == Path.home() / "Library/Application Support/Music Remix"
    assert default.max_minutes == 20
    chosen = settings(tmp_path, toml=f"[stems]\nfolder = '{tmp_path}/mine'\nmax_minutes = 45\n")
    assert (chosen.folder, chosen.max_minutes) == (tmp_path / "mine", 45)
    assert settings(tmp_path, toml="[stems]\nfolder = '~/Stems'\n").folder == Path.home() / "Stems"


@pytest.mark.parametrize(
    "toml",
    ["folder = 'stems'", "folder = ''", "folder = 3", "max_minutes = 0", "max_minutes = 'ten'",
     "max_minutes = true", "max_minutes = nan", "max_minutes = inf"],
)  # fmt: skip
def test_bad_settings_are_refused(tmp_path: Path, toml: str) -> None:
    with pytest.raises(ConfigError):
        settings(tmp_path, toml=f"[stems]\n{toml}\n")


def test_setup_is_a_command_and_no_arguments_still_starts_the_server(tmp_path: Path) -> None:
    assert settings(tmp_path, "setup").setup is True
    assert settings(tmp_path).setup is False


def test_only_the_macos_modules_know_about_afconvert_and_demucs() -> None:
    sources = (ROOT / "src/music_remix").rglob("*.py")
    found = {
        path.relative_to(ROOT / "src/music_remix").as_posix()
        for path in sources
        if re.search(
            r"afconvert|^\s*(?:from|import) (?:demucs_mlx|mlx|numpy)\b", path.read_text(), re.MULTILINE
        )
    }
    assert found <= {"macos/reader.py", "macos/engine.py"}
    every = "".join(p.read_text() for p in (ROOT / "src").rglob("*.py"))
    assert "mlx_audio_io" not in every


def test_starting_the_app_does_not_load_the_engine() -> None:
    engine = "('mlx', 'numpy', 'demucs_mlx')"
    code = f"import sys, music_remix.server; print([m for m in {engine} if m in sys.modules])"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "[]"


def test_the_server_uses_the_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chosen = settings(tmp_path, toml=f"[stems]\nfolder = '{tmp_path}/mine'\nmax_minutes = 3\n")
    splits = server.splits_for(chosen)
    assert (splits.folder, splits.max_minutes) == (tmp_path / "mine", 3)
