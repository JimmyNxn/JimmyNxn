"""Configuration, read once from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _csv(name: str) -> frozenset[str]:
    raw = os.getenv(name, "")
    return frozenset(v.strip().lower() for v in raw.split(",") if v.strip())


@dataclass(frozen=True)
class Settings:
    # Garmin
    garmin_tokens: str = field(
        default_factory=lambda: str(
            Path(os.getenv("GARMINTOKENS", "~/.garminconnect")).expanduser()
        )
    )
    garmin_tokens_b64: str | None = field(default_factory=lambda: os.getenv("GARMIN_TOKENS_B64"))

    # HTTP transport
    host: str = field(default_factory=lambda: os.getenv("HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "8000")))
    base_url: str | None = field(default_factory=lambda: os.getenv("BASE_URL"))

    # GitHub OAuth (used to authenticate *you* when Claude connects)
    github_client_id: str | None = field(default_factory=lambda: os.getenv("GITHUB_CLIENT_ID"))
    github_client_secret: str | None = field(
        default_factory=lambda: os.getenv("GITHUB_CLIENT_SECRET")
    )
    jwt_signing_key: str | None = field(default_factory=lambda: os.getenv("JWT_SIGNING_KEY"))

    # Allow-list. Numeric IDs are preferred: logins can be renamed and re-registered.
    allowed_github_ids: frozenset[str] = field(
        default_factory=lambda: _csv("ALLOWED_GITHUB_USER_IDS")
    )
    allowed_github_logins: frozenset[str] = field(
        default_factory=lambda: _csv("ALLOWED_GITHUB_LOGINS")
    )

    # Escape hatch for local testing only.
    allow_unauthenticated: bool = field(
        default_factory=lambda: os.getenv("ALLOW_UNAUTHENTICATED", "").lower() in {"1", "true"}
    )

    def oauth_configured(self) -> bool:
        return bool(
            self.github_client_id
            and self.github_client_secret
            and self.base_url
            and self.jwt_signing_key
        )

    def allowlist_configured(self) -> bool:
        return bool(self.allowed_github_ids or self.allowed_github_logins)
