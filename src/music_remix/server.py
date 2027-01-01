"""The local web server. It answers this computer and nobody else."""

import ipaddress
import socket
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from music_remix.config import Settings, loopback_host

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


class LocalOnly:
    """Refuse requests from other computers, and requests meant for another site (DNS rebinding)."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        client = scope.get("client")
        if (
            not client
            or not is_loopback(client[0])
            or not is_local_host_header(Headers(scope=scope).get("host", ""))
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


def create_app(static: Path = STATIC) -> FastAPI:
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


def serve(settings: Settings) -> None:
    sock = open_socket(settings.host, settings.port)
    shown = f"[{settings.host}]" if ":" in settings.host else settings.host
    print(f"Music Remix is at http://{shown}:{settings.port}", flush=True)
    config = uvicorn.Config(create_app(), log_level="warning", proxy_headers=False, server_header=False)
    uvicorn.Server(config).run(sockets=[sock])
