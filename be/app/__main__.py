import argparse
import sys
from pathlib import Path

import uvicorn

from app.core.config import ConfigError, load_settings


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app", description="Start the backend.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true", help="restart when the code changes")
    args = parser.parse_args()

    try:
        load_settings()
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1

    uvicorn.run(
        "app.main:app_from_env",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
        reload_dirs=[str(Path(__file__).parent)] if args.reload else None,
        # Otherwise uvicorn trusts the X-Forwarded-For header a client sends.
        proxy_headers=False,
        server_header=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
