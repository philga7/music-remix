import hashlib
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from music_remix.config import ConfigError, load_settings
from music_remix.server import create_app, open_socket

ROOT = Path(__file__).parents[1]
REFUSED = [
    "0.0.0.0", "::", "", "*", "0", "192.168.1.20", "10.0.0.5", "169.254.1.1", "8.8.8.8",
    "::ffff:192.168.1.20", "fe80::1", "example.com", "my-mac.local", "127.1.evil.com",
]  # fmt: skip


def settings(tmp_path: Path, *argv: str, env: dict[str, str] | None = None, toml: str | None = None):  # type: ignore[no-untyped-def]
    if toml is not None:
        (tmp_path / "music-remix.toml").write_text(toml)
    return load_settings(list(argv), env=env or {}, cwd=tmp_path)


def test_default_is_loopback(tmp_path: Path) -> None:
    assert settings(tmp_path).host == "127.0.0.1"


@pytest.mark.parametrize(
    ("asked", "got"), [("127.0.0.1", "127.0.0.1"), ("localhost", "127.0.0.1"), ("::1", "::1")]
)
def test_loopback_names_are_accepted(tmp_path: Path, asked: str, got: str) -> None:
    assert settings(tmp_path, "--host", asked).host == got


@pytest.mark.parametrize("host", REFUSED)
def test_other_hosts_are_refused_from_every_source(tmp_path: Path, host: str) -> None:
    with pytest.raises(ConfigError, match="this computer only"):
        settings(tmp_path, f"--host={host}")
    with pytest.raises(ConfigError, match="this computer only"):
        settings(tmp_path, env={"MUSIC_REMIX_HOST": host})
    with pytest.raises(ConfigError, match="this computer only"):
        settings(tmp_path, toml=f'[server]\nhost = "{host}"\n')


def test_a_bad_host_is_refused_even_when_another_source_wins(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        settings(tmp_path, "--host", "127.0.0.1", env={"MUSIC_REMIX_HOST": "0.0.0.0"})


def test_port_order_is_command_line_then_environment_then_file(tmp_path: Path) -> None:
    toml, env = "[server]\nport = 9001\n", {"MUSIC_REMIX_PORT": "9002"}
    assert settings(tmp_path, toml=toml).port == 9001
    assert settings(tmp_path, env=env, toml=toml).port == 9002
    assert settings(tmp_path, "--port", "9003", env=env, toml=toml).port == 9003
    for bad in ("0", "70000", "http"):
        with pytest.raises(ConfigError):
            settings(tmp_path, env={"MUSIC_REMIX_PORT": bad})


def test_socket_itself_refuses_a_wider_address() -> None:
    with pytest.raises(ConfigError):
        open_socket("0.0.0.0", 0)
    with open_socket("127.0.0.1", 0) as sock:
        assert sock.getsockname()[0] == "127.0.0.1"


@pytest.mark.parametrize("env_host", ["0.0.0.0", "192.168.1.20"])
def test_process_exits_instead_of_starting(tmp_path: Path, env_host: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "music_remix"],
        cwd=tmp_path, env={"MUSIC_REMIX_HOST": env_host}, capture_output=True, text=True, timeout=20,
    )  # fmt: skip
    assert result.returncode == 2
    assert "this computer only" in result.stderr


def test_process_listens_on_loopback(tmp_path: Path) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    (tmp_path / "music-remix.toml").write_text(f"[stems]\nfolder = '{tmp_path}/data'\n")
    process = subprocess.Popen(
        [sys.executable, "-m", "music_remix", "--port", str(port)], cwd=tmp_path, env={}
    )
    try:
        for _ in range(100):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as response:
                    assert response.status == 200
                break
            except (ConnectionError, urllib.error.URLError):
                time.sleep(0.1)
        else:
            pytest.fail("the server did not start")
        if sys.platform == "linux":  # elsewhere 127.0.0.2 is not set up, so this would prove nothing
            with socket.socket() as other, pytest.raises(OSError):
                other.settimeout(1)
                other.connect(("127.0.0.2", port))  # a wildcard bind would answer here
    finally:
        process.terminate()
        process.wait(10)


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(), base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000))


def test_page_loads_the_ledger_tokens_and_fonts(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200
    assert "Music Remix" in page.text
    (href,) = re.findall(r'<link rel="stylesheet"[^>]* href="([^"]+)"', page.text)
    styles = client.get(href)
    assert styles.headers["content-type"].startswith("text/css")
    assert "--ledger-bg:#0a0a0b" in styles.text.replace(" ", "")
    served = {
        hashlib.sha256(client.get(str(styles.url.join(url))).content).hexdigest()
        for url in re.findall(r"url\([\"']?([^\"')]+\.woff2)", styles.text)
    }
    pinned = {
        hashlib.sha256(f.read_bytes()).hexdigest() for f in (ROOT / "design/ledger/fonts").glob("*.woff2")
    }
    assert len(pinned) == 2
    assert served == pinned


def test_page_may_load_only_from_itself(client: TestClient) -> None:
    page = client.get("/")
    assert "default-src 'self'" in page.headers["content-security-policy"]
    assert not re.findall(r'(?:src|href)="(?:https?:)?//', page.text)


@pytest.mark.parametrize(
    "path", ["/docs", "/redoc", "/openapi.json", "/../pyproject.toml", "/%2e%2e/%2e%2e/server.py"]
)
def test_nothing_else_is_served(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


@pytest.mark.parametrize("host", ["evil.example", "192.168.1.20:8765", "127.0.0.1.evil.example", ""])
def test_foreign_host_header_is_refused(client: TestClient, host: str) -> None:
    assert client.get("/", headers={"host": host}).status_code == 403


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "[::1]:8765", "localhost"])
def test_local_host_header_is_accepted(client: TestClient, host: str) -> None:
    assert client.get("/", headers={"host": host}).status_code == 200


def test_requests_from_another_computer_are_refused() -> None:
    """Covers someone running the app under another server on a wider address."""
    client = TestClient(create_app(), base_url="http://127.0.0.1", client=("192.168.1.30", 50000))
    assert client.get("/").status_code == 403


def test_unbuilt_page_says_how_to_build_it(tmp_path: Path) -> None:
    client = TestClient(create_app(static=tmp_path), base_url="http://127.0.0.1", client=("127.0.0.1", 1))
    response = client.get("/")
    assert response.status_code == 503
    assert "npm run build --prefix web" in response.text
