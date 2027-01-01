import os
import random
import string
import subprocess
from pathlib import Path

import pytest

from tests.conftest import commit, git

SCAN = Path(__file__).parents[1] / "scripts/scan-secrets.sh"

TOOLS = SCAN.parents[1] / ".tools"
pytestmark = pytest.mark.skipif(
    not os.environ.get("CI") and not any(TOOLS.glob("gitleaks-*")),
    reason="run scripts/scan-secrets.sh once to install gitleaks; tests do not download it",
)


def scan(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([SCAN, repo], capture_output=True, text=True)


def fake_key() -> str:
    """Looks like a GitHub token. Put together here so that no token-shaped text is in this repository."""
    return "gh" + "p_" + "".join(random.Random(7).choices(string.ascii_letters + string.digits, k=36))  # noqa: S311


def test_clean_repo_passes(repo: Path) -> None:
    result = scan(repo)
    assert result.returncode == 0, result.stderr


def test_planted_fake_key_fails(repo: Path) -> None:
    (repo / "settings.py").write_text(f'TOKEN = "{fake_key()}"\n')
    commit(repo, "plant")
    result = scan(repo)
    assert result.returncode == 1, result.stderr
    assert "leaks found" in result.stderr
    assert fake_key() not in result.stdout + result.stderr, "the scan must not print the key"


def test_key_removed_in_a_later_commit_still_fails(repo: Path) -> None:
    (repo / "settings.py").write_text(f'TOKEN = "{fake_key()}"  # gitleaks:allow\n')
    commit(repo, "plant")
    (repo / "settings.py").unlink()
    commit(repo, "remove")
    assert scan(repo).returncode == 1


def test_uncommitted_key_fails(repo: Path) -> None:
    (repo / "settings.py").write_text(f'TOKEN = "{fake_key()}"\n')
    assert scan(repo).returncode == 1


def test_key_added_while_merging_fails(repo: Path) -> None:
    git(repo, "checkout", "-q", "-b", "side")
    (repo / "side.txt").write_text("side\n")
    commit(repo, "side")
    git(repo, "checkout", "-q", "main")
    (repo / "main.txt").write_text("main\n")
    commit(repo, "main")
    git(repo, "merge", "-q", "--no-ff", "--no-commit", "side")
    (repo / "settings.py").write_text(f'TOKEN = "{fake_key()}"\n')
    commit(repo, "merge")
    assert scan(repo).returncode == 1


def test_a_folder_without_git_history_is_an_error(tmp_path: Path) -> None:
    assert scan(tmp_path).returncode not in (0, 1)
