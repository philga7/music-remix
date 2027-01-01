"""Splits songs with demucs-mlx, on the Mac's GPU.

Only `Separator.separate_tensor` is used. demucs-mlx's own file functions need mlx-audio-io, which is left out
because it contains LGPL code.
"""

import os
import wave
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from music_remix.platforms import SETUP_COMMAND, STEMS, SongError

MODEL = "htdemucs"
FILES = (f"{MODEL}.safetensors", f"{MODEL}_config.json")
CACHE_LIMIT = 1 << 30  # bytes MLX may keep for reuse; by default it keeps several gigabytes
CHUNK = 1 << 20  # frames converted at a time
FULL_SCALE = 1 << 23  # 24-bit


class DemucsEngine:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.separator: Any = None

    def ready(self) -> bool:
        return all((self.folder / name).is_file() for name in FILES)

    def setup(self) -> None:
        from demucs_mlx import hub

        if not [p for p in hub.verify_directory(self.folder) if p.startswith(FILES)]:
            return
        try:
            hub.download_model(MODEL, self.folder)
        except hub.DownloadError as error:
            raise SongError(f"The model could not be downloaded, and nothing was kept. {error}") from error

    def split(self, wav: Path, folder: Path) -> None:
        import mlx.core as mx
        import numpy as np

        separator = self.load()
        try:
            _, stems = separator.separate_tensor(read_wav(wav), return_mx=True)
            write_stems({name: np.asarray(stems[name]) for name in STEMS}, folder)
        finally:
            mx.clear_cache()

    def load(self) -> Any:
        """Load the model the first time, and keep it."""
        if self.separator is None:
            # Set before demucs-mlx runs, so that only setup can ever download.
            os.environ["DEMUCS_MLX_NO_DOWNLOAD"] = "1"
            os.environ["DEMUCS_MLX_CACHE_DIR"] = str(self.folder)
            import mlx.core as mx
            from demucs_mlx import Separator

            mx.set_cache_limit(CACHE_LIMIT)
            try:
                self.separator = Separator(MODEL, seed=0)
            except (
                ImportError
            ) as error:  # what demucs-mlx raises when it may not download a missing or bad model
                raise SongError(f"The model is missing or damaged. Run: {SETUP_COMMAND}") from error
        return self.separator


def read_wav(path: Path) -> Any:
    """A 24-bit WAV as (channels, frames), from -1 to 1."""
    import numpy as np

    with wave.open(str(path)) as file:
        audio = np.empty((file.getnchannels(), file.getnframes()), np.float32)
        done = 0
        while data := file.readframes(CHUNK):
            raw = np.frombuffer(data, np.uint8).reshape(-1, audio.shape[0], 3)
            # The three bytes go on top of a 32-bit number, so the sign comes out right.
            wide = np.zeros((*raw.shape[:2], 4), np.uint8)
            wide[..., 1:] = raw
            audio[:, done : done + len(raw)] = (wide.view("<i4")[..., 0] >> 8).T / np.float32(FULL_SCALE)
            done += len(raw)
    return audio


def write_stems(stems: Mapping[str, Any], folder: Path) -> None:
    """Write each stem as 24-bit WAV. If any would clip, all are scaled alike, so they still add up."""
    import numpy as np

    peak = max(float(np.abs(stem).max(initial=0)) for stem in stems.values())
    if not np.isfinite(peak):
        raise ValueError("the model returned numbers that are not sound")
    top = FULL_SCALE - 1
    scale = top / max(peak, top / FULL_SCALE)
    for name, stem in stems.items():
        with wave.open(str(folder / f"{name}.wav"), "wb") as file:
            file.setnchannels(stem.shape[0])
            file.setsampwidth(3)
            file.setframerate(44_100)
            file.setnframes(stem.shape[1])
            for start in range(0, stem.shape[1], CHUNK):
                part = stem[:, start : start + CHUNK].T.astype(np.float64) * scale
                whole = np.ascontiguousarray(np.rint(part).clip(-FULL_SCALE, top).astype("<i4"))
                file.writeframesraw(whole.view(np.uint8).reshape(*whole.shape, 4)[..., :3].tobytes())
