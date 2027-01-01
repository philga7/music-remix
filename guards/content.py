"""Content guard: no audio, no model weights, nothing big.

Looks at every tracked file, every new file that git does not ignore, and every file added or changed by any
commit after `--base`, so a file that was added and then deleted in the same pull request is still caught.
"""

import argparse
import bz2
import gzip
import hashlib
import io
import lzma
import re
import subprocess
import sys
import tarfile
import tomllib
import zipfile
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath

LIMIT = 1024 * 1024
ALLOWLIST = "guards/large-files.toml"
ALLOWED_TYPES = {".woff2", ".woff", ".ttf", ".otf", ".png", ".jpg", ".jpeg", ".webp", ".avif", ".gif", ".svg"}

AUDIO = set(
    ".wav .wave .w64 .rf64 .mp3 .mp2 .flac .aiff .aif .aifc .m4a .m4b .m4p .mp4 .aac .ogg .oga .opus .wma"
    " .caf .au .snd .wv .ape .alac .mka .weba .webm .mid .midi".split()
)
WEIGHTS = set(
    ".th .pt .pth .safetensors .npz .npy .ckpt .bin .onnx .gguf .ggml .h5 .hdf5"
    " .pb .tflite .mlmodel .mlpackage .pkl".split()
)

# Enough of each header that prose starting with the same letters does not match.
AUDIO_MAGIC = re.compile(
    rb"ID3[\x02-\x04][\x00-\x0f]|fLaC\x00|fLaC[\x80]|OggS\x00"
    rb"|caff\x00\x01|\.snd\x00|wvpk..\x00|MAC .[\x00-\x1f]"
    rb"|MThd\x00\x00"
    rb"|\x1aE\xdf\xa3"  # Matroska and WebM
    rb"|\x30\x26\xb2\x75\x8e\x66\xcf\x11"  # ASF: wma
    rb"|riff\x2e\x91\xcf\x11",  # Wave64
    re.DOTALL,
)
WEIGHT_MAGIC = (
    b"GGUF",
    b"\x93NUMPY",
    b"\x89HDF\r\n\x1a\n",
    bytes.fromhex("80028a0a6cfc9c46f9206aa85019"),  # PyTorch before zip files
)
UNREADABLE_ARCHIVES = (b"7z\xbc\xaf\x27\x1c", b"Rar!\x1a\x07", b"\x28\xb5\x2f\xfd")  # the last is zstd
COMPRESSED: dict[bytes, Callable[[io.BytesIO], io.BufferedIOBase]] = {
    b"\x1f\x8b": lambda data: gzip.GzipFile(fileobj=data),
    b"BZh": bz2.BZ2File,
    b"\xfd7zXZ\x00": lzma.LZMAFile,
}
IMAGE_BRANDS = {b"avif", b"avis", b"heic", b"heix", b"mif1", b"msf1"}

MP3_BITRATES = {  # kbps by (is MPEG-1, layer)
    (True, 1): (32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
    (True, 2): (32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
    (True, 3): (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    (False, 1): (32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
    (False, 2): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    (False, 3): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}


def frame_length(data: bytes, at: int) -> int:
    """Length of the MP3 or AAC frame that starts at `at`, or 0 if none does."""
    header = data[at : at + 6]
    if len(header) < 6 or header[0] != 0xFF or header[1] & 0xE0 != 0xE0:
        return 0
    layer_bits = header[1] >> 1 & 3
    if layer_bits == 0:  # AAC in ADTS
        if header[1] & 0xF0 != 0xF0 or header[2] >> 2 & 15 > 12:
            return 0
        length = (header[3] & 3) << 11 | header[4] << 3 | header[5] >> 5
        return length if length > 7 else 0
    version, bitrate, rate = header[1] >> 3 & 3, header[2] >> 4, header[2] >> 2 & 3
    if version == 1 or bitrate in (0, 15) or rate == 3:
        return 0
    layer = 4 - layer_bits
    hertz = (44100, 48000, 32000)[rate] // {3: 1, 2: 2, 0: 4}[version]
    bits = MP3_BITRATES[version == 3, layer][bitrate - 1] * 1000
    padding = header[2] >> 1 & 1
    if layer == 1:
        return (12 * bits // hertz + padding) * 4
    return (72 if layer == 3 and version != 3 else 144) * bits // hertz + padding


def has_audio_frames(data: bytes) -> bool:
    """True when three MP3 or AAC frames follow each other near the start, which chance does not produce."""
    start = data.find(b"\xff")
    while 0 <= start < 8192:
        at = start
        for _ in range(3):
            length = frame_length(data, at)
            if not length:
                break
            at += length
        else:
            return True
        start = data.find(b"\xff", start + 1)
    return False


def kind_by_name(name: str) -> str | None:
    suffix = PurePosixPath(name).suffix.lower()
    return "audio" if suffix in AUDIO else "model weights" if suffix in WEIGHTS else None


def kind_by_bytes(data: bytes, depth: int = 0) -> str | None:
    if AUDIO_MAGIC.match(data):
        return "audio"
    if data[:4] in (b"RIFF", b"RF64", b"BW64") and data[8:12] == b"WAVE":
        return "audio"
    if data[:4] == b"FORM" and data[8:12] in (b"AIFF", b"AIFC"):
        return "audio"
    if data[4:8] == b"ftyp" and data[8:12] not in IMAGE_BRANDS:
        return "audio"
    if data.startswith(WEIGHT_MAGIC) or (
        data[8:10] == b'{"' and int.from_bytes(data[:8], "little") < 100_000_000
    ):
        return "model weights"
    if data.startswith(UNREADABLE_ARCHIVES):
        return "an archive that cannot be checked"
    return kind_in_archive(data, depth) or ("audio" if has_audio_frames(data) else None)


def kind_in_archive(data: bytes, depth: int) -> str | None:
    """Look inside zip, tar, gzip, bzip2 and xz, by the name and the first bytes of what they hold."""
    if depth > 3:
        return "an archive that cannot be checked"
    try:
        if data.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for item in archive.infolist():
                    with archive.open(item) as member:
                        if kind := kind_by_name(item.filename) or kind_by_bytes(
                            member.read(LIMIT), depth + 1
                        ):
                            return kind
        elif data[257:262] == b"ustar":
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                for info in tar:
                    content = tar.extractfile(info) if info.isfile() else None
                    if kind := kind_by_name(info.name) or kind_by_bytes(
                        content.read(LIMIT) if content else b"", depth + 1
                    ):
                        return kind
        elif opener := next((o for magic, o in COMPRESSED.items() if data.startswith(magic)), None):
            with opener(io.BytesIO(data)) as stream:
                return kind_by_bytes(stream.read(32 * LIMIT), depth + 1)
    except (
        zipfile.BadZipFile,
        tarfile.TarError,
        lzma.LZMAError,
        zlib.error,
        OSError,
        EOFError,
        RuntimeError,
    ):
        return "an archive that cannot be checked"
    return None


def git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True).stdout


def names(output: bytes) -> list[str]:
    return [name for name in output.decode(errors="surrogateescape").split("\0") if name]


def find_files(repo: Path, base: str | None) -> Iterator[tuple[str, bytes]]:
    """(path, contents) of every file to check. A file can appear more than once."""
    for path in names(git(repo, "ls-files", "-z", "--cached", "--others", "--exclude-standard")):
        file = repo / path
        if file.is_file() and not file.is_symlink():
            yield path, file.read_bytes()

    blobs = set()
    for line in names(git(repo, "ls-tree", "-r", "-z", "HEAD")):
        info, path = line.split("\t", 1)
        blobs.add((path, info.split()[2], info.split()[1]))
    if base:
        for commit in git(repo, "rev-list", "--no-merges", f"{base}..HEAD").decode().split():
            changes = names(
                git(
                    repo,
                    "diff-tree",
                    "--root",
                    "-r",
                    "-z",
                    "--no-commit-id",
                    "--no-renames",
                    "--diff-filter=AMT",
                    commit,
                )
            )
            for info, path in zip(changes[::2], changes[1::2], strict=True):
                mode, blob = info.split()[1], info.split()[3]
                blobs.add((path, blob, "commit" if mode == "160000" else "blob"))
    for path, blob, kind in sorted(blobs):
        if kind == "blob":
            yield path, git(repo, "cat-file", "blob", blob)


def check_file(path: str, data: bytes, allowed: dict[str, str]) -> list[str]:
    if kind := kind_by_name(path):
        return [f"{path}: {kind} by its name"]
    if kind := kind_by_bytes(data):
        return [f"{path}: {kind} by its contents"]
    if len(data) <= LIMIT:
        return []
    if path not in allowed:
        return [f"{path}: {len(data):,} bytes is over 1 MB and it is not in {ALLOWLIST}"]
    if PurePosixPath(path).suffix.lower() not in ALLOWED_TYPES:
        return [f"{path}: over 1 MB, and only fonts and images can be approved in {ALLOWLIST}"]
    if hashlib.sha256(data).hexdigest() != allowed[path]:
        return [f"{path}: over 1 MB and different from the copy approved in {ALLOWLIST}"]
    return []


def check(repo: Path, base: str | None = None) -> list[str]:
    allowlist = repo / ALLOWLIST
    entries = tomllib.loads(allowlist.read_text()).get("file", []) if allowlist.exists() else []
    allowed = {entry["path"]: entry["sha256"] for entry in entries}
    problems: list[str] = []
    for path, data in find_files(repo, base):
        problems += check_file(path, data, allowed)
    return sorted(set(problems))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Reject audio, model weights and large files.")
    parser.add_argument("--repo", type=Path, default=Path(__file__).parents[1])
    parser.add_argument("--base", help="also check every commit after this one")
    args = parser.parse_args(argv)
    problems = check(args.repo, args.base)
    for problem in problems:
        print(f"content guard: {problem}")
    print(f"content guard: {len(problems)} problem(s)" if problems else "content guard: OK")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
