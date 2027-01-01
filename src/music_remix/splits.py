"""Splits songs one at a time in the background, and keeps the results in one folder.

splits/<id>/                 four stems and split.json; appears only when a split is complete
.music-remix-working/<id>/   the song and the stems so far; deleted afterwards, or at the next start
.music-remix-lock            held by the one copy of the app that may split into this folder

The folder can be one that already holds someone's files, so nothing else in it is ever deleted.
"""

import json
import logging
import queue
import re
import shutil
import threading
import time
import uuid
import wave
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, Literal
from urllib.parse import unquote

from music_remix.platforms import STEMS, SongError, Tools, too_long

MAX_BYTES = 1 << 30
SPARE_BYTES = 500_000_000  # left free on the disk after a split
ID = re.compile(r"[0-9a-f]{32}")
LEFTOVER = re.compile(r"(?:deleted-)?[0-9a-f]{32}")
NO_ROOM = "There is not enough room on the disk. Delete some splits or other files first."
NO_FOLDER = "The stems folder cannot be written to. Check the folder in music-remix.toml."
log = logging.getLogger(__name__)


class Busy(Exception):
    """A song is already being split. Its text is shown in the page."""


@dataclass
class Job:
    name: str
    folder: Path
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: Literal["uploading", "splitting", "done", "failed"] = "uploading"
    error: str | None = None
    started: float = field(default_factory=time.monotonic)
    stopped: float | None = None

    @property
    def song(self) -> Path:
        return self.folder / "song"

    def view(self) -> dict[str, Any]:
        elapsed = (self.stopped or time.monotonic()) - self.started
        return {
            "id": self.id,
            "name": self.name,
            "state": self.state,
            "error": self.error,
            "elapsed": round(elapsed, 1),
        }


class Splits:
    def __init__(
        self, folder: Path, tools: Tools | None, *, max_minutes: float = 20, max_bytes: int = MAX_BYTES
    ) -> None:
        self.folder = folder
        self.tools = tools
        self.max_minutes = max_minutes
        self.max_bytes = max_bytes
        self.job: Job | None = None
        self.lock = threading.Lock()
        # One thread for every split, because the engine keeps its model on the thread that loaded it.
        self.queue: queue.SimpleQueue[Job] = queue.SimpleQueue()
        self.worker: threading.Thread | None = None
        self.claim: IO[str] | None = None
        if self.working.is_dir():
            self.take_folder()

    @property
    def working(self) -> Path:
        return self.folder / ".music-remix-working"

    @property
    def finished(self) -> Path:
        return self.folder / "splits"

    def take_folder(self) -> bool:
        """Become the one copy of the app that splits into this folder, and clear up after a crash."""
        if self.claim:
            return True
        import fcntl  # not on Windows, where nothing gets this far

        claim = (self.folder / ".music-remix-lock").open("w")
        try:
            fcntl.flock(claim, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            claim.close()
            return False
        self.claim = claim  # kept open: the lock goes when the app does
        for left in self.working.glob("*"):
            if LEFTOVER.fullmatch(left.name):
                shutil.rmtree(left, ignore_errors=True)
        return True

    def begin(self, name: str, size: int = 0) -> Job:
        """Reserve the one place for a split, and make a folder to upload a song of `size` bytes into."""
        with self.lock:
            if self.job and self.job.state in ("uploading", "splitting"):
                raise Busy("One song at a time. Wait for the current one to finish.")
            self.folder.mkdir(parents=True, exist_ok=True)
            if not self.take_folder():
                raise Busy("Another copy of Music Remix is using this stems folder. Close it first.")
            if self.free() < size + SPARE_BYTES:
                raise SongError(NO_ROOM)
            previous = self.job
            job = Job(clean_name(name), Path())
            job.folder = self.working / job.id
            self.job = job
        try:
            job.folder.mkdir(parents=True)
        except BaseException:
            self.job = previous
            raise
        return job

    def free(self) -> int:
        return shutil.disk_usage(self.folder).free

    def abandon(self, job: Job) -> None:
        """The song never arrived."""
        shutil.rmtree(job.folder, ignore_errors=True)
        self.job = None

    def start(self, job: Job) -> None:
        job.state = "splitting"
        if not self.worker:
            self.worker = threading.Thread(target=self.work, name="splitter", daemon=True)
            self.worker.start()
        self.queue.put(job)

    def work(self) -> None:
        while True:
            job = self.queue.get()
            error = None
            try:
                self.split(job)
            except SongError as problem:
                error = str(problem)
            except Exception:
                log.exception("A split failed")
                error = "Splitting failed. The details are in the window where the app was started."
            if error and self.free() < SPARE_BYTES:
                error = NO_ROOM  # whatever went wrong, this is the likely reason
            shutil.rmtree(job.folder, ignore_errors=True)
            job.stopped = time.monotonic()
            job.error = error
            job.state = "failed" if error else "done"

    def split(self, job: Job) -> None:
        assert self.tools
        wav, stems = job.folder / "song.wav", job.folder / "stems"
        self.tools.reader.convert(job.song, wav, self.max_minutes * 60)
        job.song.unlink()
        with wave.open(str(wav)) as file:
            seconds = file.getnframes() / file.getframerate()
        if not seconds:
            raise SongError("This file has no sound in it.")
        if seconds > self.max_minutes * 60:
            raise too_long(self.max_minutes * 60)
        if self.free() < wav.stat().st_size * len(STEMS) + SPARE_BYTES:
            raise SongError(NO_ROOM)
        stems.mkdir()
        self.tools.engine.split(wav, stems)
        created = datetime.now(UTC).isoformat()
        record = {"name": job.name, "seconds": round(seconds, 1), "created": created}
        (stems / "split.json").write_text(json.dumps(record))
        self.finished.mkdir(exist_ok=True)
        stems.rename(self.finished / job.id)

    def all(self) -> list[dict[str, Any]]:
        """Every finished split, newest first."""
        found = []
        for folder in self.finished.glob("*"):
            try:
                record = json.loads((folder / "split.json").read_text())
                found.append(
                    {key: record[key] for key in ("name", "seconds", "created")} | {"id": folder.name}
                )
            except (OSError, ValueError, KeyError, TypeError):
                continue  # not something this app finished
        return sorted(found, key=lambda split: str(split["created"]), reverse=True)

    def stem(self, id: str, stem: str) -> Path | None:
        path = self.finished / id / f"{stem}.wav"
        return path if ID.fullmatch(id) and stem in STEMS and path.is_file() else None

    def delete(self, id: str) -> bool:
        folder = self.finished / id
        if not ID.fullmatch(id) or not folder.is_dir():
            return False
        # Moved first, so that an interrupted delete never leaves half a split in the list.
        gone = self.working / f"deleted-{id}"
        self.working.mkdir(exist_ok=True)
        try:
            folder.rename(gone)
        except FileNotFoundError:
            return False  # another tab was faster
        shutil.rmtree(gone, ignore_errors=True)
        return True


def clean_name(name: str) -> str:
    """The file's own name, for showing only. Never used in a path."""
    last = re.split(r"[/\\]", unquote(name))[-1]
    return "".join(c for c in last if c.isprintable()).strip()[:200] or "Untitled"
