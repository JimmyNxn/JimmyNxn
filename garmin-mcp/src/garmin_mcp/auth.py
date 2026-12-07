"""Authentication (who is Claude acting for?) and authorization (are they allowed?).

Claude's custom connectors speak MCP OAuth 2.1 with dynamic client registration.
GitHub does not support DCR, so FastMCP's GitHubProvider runs an OAuth proxy:
Claude registers with *this* server, you sign in with GitHub, and this server
issues its own short-lived tokens. Signing in proves identity only, so every
request is then checked against an explicit allow-list of GitHub accounts.
Without that list, anyone with a GitHub account could read your Garmin data.
"""

from __future__ import annotations

import logging

from fastmcp.server.auth import AuthContext
from fastmcp.server.auth.providers.github import GitHubProvider
from fastmcp.server.middleware import AuthMiddleware

from .config import Settings

log = logging.getLogger(__name__)


def build_provider(settings: Settings) -> GitHubProvider:
    return GitHubProvider(
        client_id=settings.github_client_id,
        client_secret=settings.github_client_secret,
        base_url=settings.base_url,
        # A fixed key keeps issued tokens and client registrations valid across
        # restarts; without it every deploy forces you to reconnect in Claude.
        jwt_signing_key=settings.jwt_signing_key,
        # Identity only. No repo access is requested from GitHub.
        required_scopes=["read:user"],
        # Only Claude's hosted callback may receive authorization codes.
        allowed_client_redirect_uris=[
            "https://claude.ai/api/mcp/auth_callback",
            "https://claude.com/api/mcp/auth_callback",
        ],
    )


def make_allowlist_check(settings: Settings):
    ids = settings.allowed_github_ids
    logins = settings.allowed_github_logins

    def is_allowed(ctx: AuthContext) -> bool:
        token = ctx.token
        if token is None:
            return False
        claims = token.claims or {}
        user_id = str(claims.get("sub") or "").lower()
        login = str(claims.get("login") or "").lower()
        ok = (user_id and user_id in ids) or (login and login in logins)
        if not ok:
            log.warning("Denied MCP access for GitHub user id=%s login=%s", user_id, login)
        return bool(ok)

    return is_allowed


def build_auth(settings: Settings) -> tuple[GitHubProvider, AuthMiddleware]:
    if not settings.allowlist_configured():
        raise SystemExit(
            "Refusing to start: set ALLOWED_GITHUB_USER_IDS (preferred) or "
            "ALLOWED_GITHUB_LOGINS, otherwise any GitHub user could read your data."
        )
    return build_provider(settings), AuthMiddleware(auth=make_allowlist_check(settings))
