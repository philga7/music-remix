"""Looks inside installed packages for GPL, AGPL or LGPL code that their own metadata does not mention.

Used by the license guard. It finds GNU license texts, the files of well-known copyleft libraries, and some of
those libraries compiled into another binary. It cannot find a library it has no sign of.
"""

import re
from importlib import metadata
from pathlib import Path

# The title of the license itself, alone on a line with its version below. A sentence that names it passes.
LICENSE_TITLE = re.compile(
    rb"^[ \t#*/>;]*GNU (?:LESSER |LIBRARY |AFFERO )?GENERAL PUBLIC LICENSE[ \t*]*\r?\n[\s#*/>;]*Version \d"
    # the notice at the top of a file, and the short form of it; "GPL-2.0 OR MIT" passes
    rb"|free software[^.]{0,120}?terms\s+of\s+the\s+GNU\s+(?:Lesser|Library|Affero|General)\s"
    rb"|SPDX-License-Identifier: *[AL]?GPL-[\w.+-]+[ \t*/]*$",
    re.MULTILINE | re.IGNORECASE,
)
TEXT_NAME = re.compile(r"licen[cs]e|copying|notice|third.?party|gpl", re.IGNORECASE)
LIBRARY_FILE = re.compile(
    r"(?:lib)?(?:soxr|mp3lame|sndfile|quadmath|mpg123|rubberband|aubio|essentia|keyfinder|fftw3\w*|gsl|x26[45]"
    r"|avcodec|avformat|avutil|avfilter|swresample|swscale)(?:[-_.]\S*)?\.(?:so|dylib|dll|pyd|a|lib)(?:\.[\d.]+)?",
    re.IGNORECASE,
)
# Words these libraries leave in any binary they are compiled into.
COMPILED_IN = {
    "LAME": re.compile(rb"LAME3\.\d|lame\.sf\.net"),
    "libsndfile": re.compile(rb"libsndfile-\d"),
    "libsoxr": re.compile(rb"libsoxr-\d|soxr_create"),
    "FFmpeg": re.compile(rb"license: L?GPL version"),
}
# Linux, Windows, macOS, macOS universal (32 and 64-bit), and static libraries
BINARY = (b"\x7fELF", b"MZ", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf", b"!<ar")


def check(path: list[str]) -> list[str]:
    problems = []
    for package in metadata.distributions(path=path):
        label = f"python {package.name} {package.version}"
        if package.files is None:
            problems.append(f"{label}: has no list of its files, so they cannot be checked")
            continue
        for entry in package.files:
            file = Path(str(package.locate_file(entry)))
            if file.is_file() and (found := copyleft_in(file, str(entry))):
                problems.append(f"{label}: {entry} {found}, whatever the package says its license is")
    return sorted(set(problems))


def copyleft_in(file: Path, name_in_package: str) -> str | None:
    if LIBRARY_FILE.fullmatch(file.name):
        return "is a GPL or LGPL library"
    with file.open("rb") as opened:
        binary = opened.read(4).startswith(BINARY)
    if binary:
        content = file.read_bytes()
        for name, sign in COMPILED_IN.items():
            if sign.search(content):
                return f"contains {name}, which is GPL or LGPL"
    elif TEXT_NAME.search(name_in_package) and LICENSE_TITLE.search(file.read_bytes()):
        return "is a GPL, AGPL or LGPL license"
    return None
