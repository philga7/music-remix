import os
import sys
from pathlib import Path

from music_remix.config import ConfigError, load_settings


def main() -> int:
    try:
        settings = load_settings(None, env=os.environ, cwd=Path.cwd())
    except ConfigError as error:
        print(f"music-remix: {error}", file=sys.stderr)
        return 2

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


if __name__ == "__main__":
    sys.exit(main())
