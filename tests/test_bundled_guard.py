"""The license guard looks inside installed packages, not only at what they say about themselves."""

import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path

import pytest

from guards import bundled, licenses

ROOT = Path(__file__).parents[1]
MACH_O = b"\xcf\xfa\xed\xfe"
ELF = b"\x7fELF"
LGPL = """
                  GNU LESSER GENERAL PUBLIC LICENSE
                       Version 2.1, February 1999

 Copyright (C) 1991, 1999 Free Software Foundation, Inc.
"""
# MPL 2.0 names the GNU licenses in the middle of a sentence. pathspec, which mypy needs, ships this text.
MPL = """Mozilla Public License Version 2.0
1.12. "Secondary License"
    means either the GNU General Public License, Version 2.0, the GNU
    Lesser General Public License, Version 2.1, the GNU Affero General
    Public License, Version 3.0, or any later versions of those
    licenses.
"""


def install(site: Path, files: dict[str, str | bytes], name: str = "innocent") -> list[str]:
    """Put a package that says it is MIT in `site`, and return what the guard says about it."""
    info = f"{name}-1.0.dist-info"
    files = {
        f"{info}/METADATA": f"Metadata-Version: 2.4\nName: {name}\nVersion: 1.0\nLicense: MIT\n",
        **files,
    }
    for path, content in files.items():
        (site / path).parent.mkdir(parents=True, exist_ok=True)
        (site / path).write_bytes(content if isinstance(content, bytes) else content.encode())
    (site / info / "RECORD").write_text("".join(f'"{path}",,\n' for path in [*files, f"{info}/RECORD"]))
    return bundled.check([str(site)])


@pytest.mark.parametrize(
    ("path", "content"),
    [
        ("innocent/licenses/libsoxr/COPYING.LGPL", LGPL),
        ("innocent/NOTICES.md", f"# lame\n\n{LGPL}"),
        ("innocent/LICENSE.txt", "MIT License\n\n" + LGPL.replace("LESSER ", "").replace("2.1", "3")),
        ("innocent/.dylibs/libsoxr.0.1.2.dylib", MACH_O),
        ("innocent.libs/libsndfile-4f1b.so.1.0.37", ELF),
        ("innocent/libmp3lame.0.dylib", MACH_O),
        ("innocent.libs/libquadmath-96973f99.so.0.0.0", ELF),
        ("innocent/_core.so", MACH_O + b"\0LAME3.100\0"),
        ("innocent/_core.cpython-312-darwin.so", MACH_O + b"\0http://lame.sf.net\0"),
        ("innocent/_core.pyd", b"MZ\x90\0" + b"\0libsndfile-1.2.2\0"),
        ("innocent/_core.so", ELF + b"\0libsoxr-0.1.3\0"),
        ("innocent/lib/libwhatever.a", b"!<arch>\n" + b"\0LAME3.100\0"),
        ("innocent/lib/libmp3lame.a", b"!<arch>\n"),
        ("innocent/_core.so", b"\xca\xfe\xba\xbf" + b"\0LAME3.100\0"),
        ("innocent/COPYING", "// GNU GENERAL PUBLIC LICENSE\n//   Version 3, 29 June 2007\n"),
        ("innocent/LICENSE", "SPDX-License-Identifier: LGPL-2.1-or-later\n"),
        (
            "innocent/NOTICE",
            "This library is free software; you can redistribute it and/or\nmodify it under"
            " the terms of the GNU Lesser General Public\nLicense as published by",
        ),
        ("innocent/tool", ELF + b"\0libavcodec license: LGPL version 2.1 or later\0"),
    ],
)
def test_package_that_says_mit_but_bundles_copyleft_code_fails(
    tmp_path: Path, path: str, content: str | bytes
) -> None:
    (problem,) = install(tmp_path, {path: content})
    assert "innocent 1.0" in problem
    assert Path(path).name in problem


@pytest.mark.parametrize(
    ("path", "content"),
    [
        ("innocent/LICENSE", MPL),
        ("innocent/LICENSE", "SPDX-License-Identifier: GPL-2.0-only OR MIT\n"),
        ("innocent/readme.md", "Not under the GNU GENERAL PUBLIC LICENSE Version 3."),
        ("innocent/codec.py", "MAGIC = b'LAME3.100'"),
        ("innocent/_core.so", MACH_O + b"\0nothing to see\0"),
        ("innocent/flamegraph.so", ELF),
    ],
)
def test_package_that_only_mentions_copyleft_passes(tmp_path: Path, path: str, content: str | bytes) -> None:
    assert install(tmp_path, {path: content}) == []


def test_where_the_packages_are_installed_does_not_matter(tmp_path: Path) -> None:
    assert install(tmp_path / "license-checkout", {"innocent/readme.md": LGPL}) == []


def test_package_without_a_file_list_fails(tmp_path: Path) -> None:
    install(tmp_path, {})
    (tmp_path / "innocent-1.0.dist-info/RECORD").unlink()
    assert len(bundled.check([str(tmp_path)])) == 1


def test_the_installed_packages_pass_and_pathspec_is_one_of_them() -> None:
    assert metadata.version("pathspec")
    assert bundled.check(sys.path) == []


def test_command_line_reports_bundled_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    install(tmp_path, {"innocent/COPYING": LGPL})
    monkeypatch.syspath_prepend(str(tmp_path))
    assert licenses.main(["--repo", str(ROOT)]) == 1
    assert "innocent 1.0: innocent/COPYING" in capsys.readouterr().out


def test_the_lockfile_leaves_out_mlx_audio_io() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    names = {package["name"] for package in lock["package"]}
    assert "demucs-mlx" in names
    assert "mlx-audio-io" not in names
    wanted = {d["name"] for package in lock["package"] for d in package.get("dependencies", [])}
    assert "mlx-audio-io" not in wanted


@pytest.mark.mac
def test_reviewed_licenses_match_the_packages_that_only_a_mac_installs() -> None:
    """Linux reads these from the policy file, so they have to say what the package itself says."""
    policy = tomllib.loads((ROOT / "guards/license-policy.toml").read_text())["python"]
    for name in ("demucs-mlx", "mlx", "mlx-metal", "mlx-spectro", "numpy", "tqdm"):
        declared = licenses.declared_license(metadata.distribution(name))
        assert policy[name] == declared, name
        assert declared and re.search("MIT|BSD|MPL", declared)
