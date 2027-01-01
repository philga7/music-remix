import os
import sys
from pathlib import Path

from music_remix.config import ConfigError, load_settings
from music_remix.platforms import UNSUPPORTED, SongError, tools_for


def main() -> int:
    try:
        settings = load_settings(None, env=os.environ, cwd=Path.cwd())
    except ConfigError as error:
        print(f"music-remix: {error}", file=sys.stderr)
        return 2

    if settings.setup:
        return setup(settings.folder)

    from music_remix.server import serve

    try:
        serve(settings)
    except OSError as error:
        print(
            f"music-remix: cannot listen on {settings.host}:{settings.port}: {error.strerror}",
            file=sys.stderr,
        )
        return 1
    return 0


def setup(folder: Path) -> int:
    tools = tools_for(folder)
    if not tools:
        print(f"music-remix: {UNSUPPORTED}", file=sys.stderr)
        return 1
    try:
        tools.engine.setup()
    except SongError as error:
        print(f"music-remix: {error}", file=sys.stderr)
        return 1
    print("The model is ready. Start the app with: uv run music-remix")
    return 0


if __name__ == "__main__":
    sys.exit(main())
