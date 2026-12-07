"""Entry point.

garmin-mcp                      # stdio, for Claude Desktop / Claude Code on your machine
garmin-mcp --transport http     # remote, for a claude.ai custom connector (OAuth required)
"""

from __future__ import annotations

import argparse
import logging

from fastmcp import FastMCP

from .config import Settings
from .garmin import GarminSession, seed_tokenstore
from .tools import register

INSTRUCTIONS = (
    "Read-only access to the user's personal Garmin Connect data: daily wellness, sleep, "
    "HRV, stress, Body Battery, training readiness/status, body composition and activities. "
    "Dates are YYYY-MM-DD in the user's local time. Distances are metres, durations seconds, "
    "speeds m/s unless a field says otherwise. Prefer ranged tools over many single-day calls."
)


def build_server(settings: Settings, transport: str) -> FastMCP:
    auth = None
    middleware = []
    if transport == "http":
        if settings.oauth_configured():
            from .auth import build_auth

            auth, allowlist = build_auth(settings)
            middleware.append(allowlist)
        elif settings.allow_unauthenticated and settings.host in {"127.0.0.1", "localhost"}:
            logging.getLogger(__name__).warning(
                "HTTP transport running WITHOUT auth on %s (local testing only)", settings.host
            )
        else:
            raise SystemExit(
                "HTTP transport needs GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET, BASE_URL and "
                "JWT_SIGNING_KEY. (ALLOW_UNAUTHENTICATED=1 is only honoured on 127.0.0.1.)"
            )

    mcp = FastMCP("Garmin", instructions=INSTRUCTIONS, auth=auth, middleware=middleware)
    seed_tokenstore(settings.garmin_tokens, settings.garmin_tokens_b64)
    register(mcp, GarminSession(settings.garmin_tokens))

    @mcp.custom_route("/healthz", methods=["GET"])
    async def healthz(_request):
        from starlette.responses import PlainTextResponse

        return PlainTextResponse("ok")

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Garmin Connect MCP server")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # Never log request bodies or tokens from the Garmin client.
    logging.getLogger("garminconnect").setLevel(logging.WARNING)

    settings = Settings()
    mcp = build_server(settings, args.transport)
    if args.transport == "http":
        mcp.run(transport="http", host=settings.host, port=settings.port, path="/mcp")
    else:
        mcp.run()


if __name__ == "__main__":
    main()
