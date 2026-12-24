"""Entry point: configure logging, register handlers and middleware, run the bot.

python main.py
"""

from __future__ import annotations

import sys

from bot import ConfigurationError, VKWeatherBot
from handlers import LABELERS
from middleware import MessageActivityMiddleware


def create_bot() -> VKWeatherBot:
    app = VKWeatherBot.from_env()
    app.setup_logging()
    app.register_middleware(MessageActivityMiddleware)
    app.register_handlers(*LABELERS)
    app.register_error_handlers()
    return app


def main() -> int:
    try:
        app = create_bot()
    except ConfigurationError as error:
        print(f"Configuration error: {error}", file=sys.stderr)
        return 1
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
