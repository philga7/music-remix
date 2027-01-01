"""The local web server. It answers this computer and nobody else."""

import errno
import ipaddress
import socket
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from music_remix.config import Settings, loopback_host
from music_remix.platforms import SETUP_COMMAND, STEMS, UNSUPPORTED, SongError, tools_for
from music_remix.splits import NO_FOLDER, NO_ROOM, Busy, Splits

STATIC = Path(__file__).parent / "static"
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'; object-src 'none'"
)


def is_loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def is_local_host_header(value: str) -> bool:
    name = value.rsplit(":", 1)[0] if not value.endswith("]") else value
    return name == "localhost" or is_loopback(name.strip("[]"))


def may_change_things(scope: Scope, headers: Headers) -> bool:
    """Only this app's own page may. Browsers put the page's address in Origin, and no website can fake it."""
    if scope["type"] == "http" and scope["method"] in ("GET", "HEAD", "OPTIONS"):
        return True
    return headers.get("origin") == f"http://{headers.get('host')}"


class LocalOnly:
    """Refuse requests from other computers, requests meant for another site (DNS rebinding), and changes
    that another website asks for."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        client, headers = scope.get("client"), Headers(scope=scope)
        if (
            not client
            or not is_loopback(client[0])
            or not is_local_host_header(headers.get("host", ""))
            or not may_change_things(scope, headers)
        ):
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            response = PlainTextResponse("Music Remix answers this computer only.", status_code=403)
            return await response(scope, receive, send)

        async def send_with_policy(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [
                    *message["headers"],
                    (b"content-security-policy", CONTENT_SECURITY_POLICY.encode()),
                    (b"x-content-type-options", b"nosniff"),
                ]
            await send(message)

        await self.app(scope, receive, send_with_policy)


def add_api(app: FastAPI, splits: Splits) -> None:
    def problem() -> tuple[str, str | None] | None:
        """Why songs cannot be split right now, and the command that fixes it."""
        if not splits.tools:
            return UNSUPPORTED, None
        if not splits.tools.engine.ready():
            return "The model that splits songs is not on this computer yet.", SETUP_COMMAND
        return None

    @app.get("/api/splits")
    def state() -> dict[str, Any]:
        text, command = problem() or (None, None)
        job = splits.job
        return {
            "ready": text is None,
            "problem": text,
            "command": command,
            "job": job.view() if job else None,
            "splits": [
                split | {"stems": {stem: f"/api/splits/{split['id']}/{stem}.wav" for stem in STEMS}}
                for split in splits.all()
            ],
        }

    @app.post("/api/splits", status_code=202)
    async def start(request: Request) -> dict[str, str]:
        if found := problem():
            text, command = found
            raise HTTPException(503, f"{text} Run: {command}" if command else text)
        too_big = HTTPException(
            413, f"This file is over {splits.max_bytes / 1e9:.1f} GB, which is the limit."
        )
        declared = int(request.headers.get("content-length") or 0)
        if declared > splits.max_bytes:
            raise too_big
        try:
            job = splits.begin(request.headers.get("x-song-name", ""), declared)
        except Busy as busy:
            raise HTTPException(409, str(busy)) from None
        except SongError as error:
            raise HTTPException(507, str(error)) from None
        except OSError:
            raise HTTPException(507, NO_FOLDER) from None
        try:
            size = 0
            with job.song.open("wb") as file:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > splits.max_bytes:
                        raise too_big
                    file.write(chunk)
        except BaseException as error:
            splits.abandon(job)
            if isinstance(error, ClientDisconnect):  # the page was closed halfway, so nobody reads this
                raise HTTPException(400, "The song did not arrive.") from None
            if isinstance(error, OSError) and not isinstance(error, ConnectionError):
                raise HTTPException(507, NO_ROOM if error.errno == errno.ENOSPC else NO_FOLDER) from None
            raise
        splits.start(job)
        return {"id": job.id}

    @app.get("/api/splits/{id}/{stem}.wav")
    def play(id: str, stem: str) -> FileResponse:
        path = splits.stem(id, stem)
        if not path:
            raise HTTPException(404, "There is no such stem.")
        return FileResponse(path, media_type="audio/wav", headers={"cache-control": "no-store"})

    @app.delete("/api/splits/{id}", status_code=204)
    def delete(id: str) -> None:
        if not splits.delete(id):
            raise HTTPException(404, "There is no such split.")


def create_app(static: Path = STATIC, splits: Splits | None = None) -> FastAPI:
    # The built-in API pages load scripts from a CDN, so they stay off.
    app = FastAPI(title="Music Remix", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(LocalOnly)

    @app.get("/", response_model=None)
    def page() -> FileResponse | PlainTextResponse:
        index = static / "index.html"
        if not index.exists():
            return PlainTextResponse(
                "The page is not built yet. Run: npm run build --prefix web", status_code=503
            )
        return FileResponse(index, headers={"cache-control": "no-cache"})

    if splits:
        add_api(app, splits)
    app.mount("/assets", StaticFiles(directory=static / "assets", check_dir=False))
    return app


def open_socket(host: str, port: int) -> socket.socket:
    """Bind the listening socket here, so that no other setting can widen it."""
    host = loopback_host(host)
    sock = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
    except OSError:
        sock.close()
        raise
    return sock


def splits_for(settings: Settings) -> Splits:
    return Splits(settings.folder, tools_for(settings.folder), max_minutes=settings.max_minutes)


def serve(settings: Settings) -> None:
    sock = open_socket(settings.host, settings.port)
    shown = f"[{settings.host}]" if ":" in settings.host else settings.host
    print(f"Music Remix is at http://{shown}:{settings.port}", flush=True)
    config = uvicorn.Config(
        create_app(splits=splits_for(settings)), log_level="warning", proxy_headers=False, server_header=False
    )
    uvicorn.Server(config).run(sockets=[sock])
