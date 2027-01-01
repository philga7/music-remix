import json
import shutil
from pathlib import Path

import pytest

from guards import licenses
from guards.licenses import Package

ROOT = Path(__file__).parents[1]


def check(name: str = "thing", license: str | None = "MIT") -> list[str]:
    return licenses.check([Package("python", name, "1.0", license)])


@pytest.mark.parametrize(
    "license",
    [
        "MIT",
        "BSD-3-Clause AND 0BSD AND MIT",
        "MPL-2.0",
        "MIT License",
        "GPL-3.0-only OR MIT",
        "(MIT OR GPL-2.0-or-later) AND ISC",
    ],
)
def test_permissive_licenses_pass(license: str) -> None:
    assert check(license=license) == []


@pytest.mark.parametrize(
    "license",
    [
        "GPL-3.0-only",
        "GPL-2.0-or-later",
        "AGPL-3.0",
        "LGPL-2.1-or-later",
        "MIT AND LGPL-3.0-or-later",
        "(GPL-2.0 OR AGPL-3.0)",
        "GPLv3",
        "GNU General Public License v3 (GPLv3)",
        "GNU Lesser General Public License v2 or later (LGPLv2+)",
        "GNU Affero General Public License v3",
        "GPL-2.0-only WITH Classpath-exception-2.0",
    ],
)
def test_copyleft_licenses_fail(license: str) -> None:
    assert len(check(license=license)) == 1


@pytest.mark.parametrize(
    "license",
    [
        None,
        "",
        "UNKNOWN",
        "SEE LICENSE IN LICENSE.txt",
        "LICENSE.txt",
        "Proprietary",
        "Copyright (c) 2020 Someone",
        "Free for non-commercial use",
        "Affero General Public License",
        "MIT AND Whatever",
    ],
)
def test_missing_license_fails(license: str | None) -> None:
    assert len(check(license=license)) == 1


@pytest.mark.parametrize(
    "name",
    [
        "rubberband",
        "rubber-band",
        "Rubber_Band",
        "rubberband-web",
        "pyrubberband",
        "essentia",
        "essentia.js",
        "essentia-tensorflow",
        "aubio",
        "aubiojs",
        "libkeyfinder",
        "pedalboard",
        "mixxx",
        "@scope/mixxx",
        "mlx-audio-io",
        "mlx_audio_io",
        "soundfile",
        "PySoundFile",
    ],
)
def test_deny_list_fails_even_with_a_permissive_license(name: str) -> None:
    assert any("deny-list" in p for p in check(name=name, license="MIT"))


def test_deny_list_does_not_catch_lookalikes() -> None:
    assert check(name="essentials") == []


def test_frontend_lockfile_is_read(tmp_path: Path) -> None:
    lock = tmp_path / "package-lock.json"
    lock.write_text(
        json.dumps(
            {
                "packages": {
                    "": {"name": "app", "license": "UNLICENSED"},
                    "node_modules/good": {"version": "1.0.0", "license": "MIT"},
                    "node_modules/good/node_modules/@x/bad": {"version": "2.0.0", "license": "GPL-3.0"},
                    "node_modules/mystery": {"version": "3.0.0"},
                }
            }
        )
    )
    problems = licenses.check(licenses.npm_packages(lock, reviewed={}))
    assert len(problems) == 2
    assert any("@x/bad" in p for p in problems)
    assert any("mystery" in p for p in problems)


def fake_install(site: Path, name: str, metadata: str) -> None:
    info = site / f"{name}-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(f"Metadata-Version: 2.4\nName: {name}\nVersion: 1.0\n{metadata}\n")


def test_installed_python_packages_are_read(tmp_path: Path) -> None:
    fake_install(tmp_path, "by-expression", "License-Expression: LGPL-3.0-or-later")
    fake_install(
        tmp_path,
        "by-classifier",
        "License: BSD\nClassifier: License :: OSI Approved :: GNU General Public License v3 (GPLv3)",
    )
    fake_install(tmp_path, "fine", "License: MIT")
    names = ["by-expression", "by-classifier", "fine", "not-installed"]
    lock = tmp_path / "uv.lock"
    lock.write_text("".join(f'[[package]]\nname = "{n}"\nversion = "1.0"\n' for n in names))
    problems = licenses.check(licenses.python_packages(lock, reviewed={}, path=[str(tmp_path)]))
    assert [p.split()[1] for p in problems] == ["by-expression", "by-classifier", "not-installed"]


def test_this_repository_passes_and_third_party_is_current() -> None:
    assert licenses.main(["--repo", str(ROOT)]) == 0


def test_stale_third_party_list_fails() -> None:
    package = Package("python", "thing", "1.0", "MIT")
    text = licenses.render(f"intro\n{licenses.START}\n{licenses.END}\noutro\n", [package])
    assert "| thing | 1.0 | MIT |" in text
    assert text.startswith("intro\n") and text.endswith("outro\n")
    assert licenses.render(text, [package]) == text
    assert licenses.render(text, []) != text


def test_command_line_fails_on_a_bad_package_and_on_a_stale_list(tmp_path: Path) -> None:
    for name in (
        "uv.lock",
        "package-lock.json",
        "web/package-lock.json",
        "THIRD_PARTY.md",
        "guards/license-policy.toml",
    ):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    run = ["--repo", str(tmp_path)]
    assert licenses.main(run) == 0

    lock = json.loads((tmp_path / "web/package-lock.json").read_text())
    lock["packages"]["node_modules/new"] = {"version": "1.0.0", "license": "MIT"}
    (tmp_path / "web/package-lock.json").write_text(json.dumps(lock))
    assert licenses.main(run) == 1, "the list is stale"
    assert licenses.main([*run, "--write"]) == 0
    assert licenses.main(run) == 0

    lock["packages"]["node_modules/new"]["license"] = "GPL-3.0"
    (tmp_path / "web/package-lock.json").write_text(json.dumps(lock))
    assert licenses.main([*run, "--write"]) == 1
