"""Thin, thread-safe wrapper around the unofficial garminconnect client.

The server never sees your Garmin password. You log in once with
`garmin-mcp-login` (which handles MFA) and the resulting tokens are stored in
GARMINTOKENS. The library refreshes them and writes them back to that path, so
the path must be on persistent, private storage.
"""

from __future__ import annotations

import base64
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import anyio
from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectNotFoundError,
    GarminConnectTooManyRequestsError,
)
from garminconnect import client as gc_client

log = logging.getLogger(__name__)
T = TypeVar("T")


class GarminUnavailable(RuntimeError):
    """Raised with a message that is safe to show to the model."""


def seed_tokenstore(tokenstore: str, b64_blob: str | None) -> None:
    """Write tokens from GARMIN_TOKENS_B64 to disk, once.

    Lets you deploy to hosts where uploading a file is awkward: set the secret,
    first boot writes it to the (persistent) token store, and from then on the
    file on disk is the source of truth because Garmin rotates refresh tokens.
    """
    if not b64_blob:
        return
    if gc_client.token_file_path(tokenstore).exists():
        return
    client = gc_client.Client()
    client.loads(base64.b64decode(b64_blob).decode())
    client.dump(tokenstore)
    log.info("Seeded Garmin token store from GARMIN_TOKENS_B64")


class GarminSession:
    def __init__(self, tokenstore: str) -> None:
        self._tokenstore = str(Path(tokenstore).expanduser())
        self._client: Garmin | None = None
        self._lock = threading.Lock()

    def _get(self) -> Garmin:
        with self._lock:
            if self._client is None:
                client = Garmin()
                try:
                    client.login(tokenstore=self._tokenstore)
                except GarminConnectAuthenticationError as exc:
                    raise GarminUnavailable(
                        "Garmin tokens are missing or expired. Run `garmin-mcp-login` "
                        "and redeploy the token store."
                    ) from exc
                self._client = client
            return self._client

    def _reset(self) -> None:
        with self._lock:
            self._client = None

    def _call_sync(self, fn: Callable[[Garmin], T]) -> T:
        try:
            return fn(self._get())
        except GarminConnectAuthenticationError as exc:
            self._reset()
            raise GarminUnavailable(
                "Garmin rejected the session; re-run `garmin-mcp-login`."
            ) from exc
        except GarminConnectTooManyRequestsError as exc:
            raise GarminUnavailable("Garmin rate limit hit; try again in a few minutes.") from exc
        except GarminConnectNotFoundError as exc:
            raise GarminUnavailable("Garmin has no data for that request.") from exc
        except GarminConnectConnectionError as exc:
            raise GarminUnavailable(f"Garmin Connect request failed: {exc}") from exc

    async def call(self, fn: Callable[[Garmin], T]) -> T:
        # garminconnect is synchronous; keep it off the event loop.
        return await anyio.to_thread.run_sync(self._call_sync, fn)


def drop_series(data: Any, max_len: int = 24) -> Any:
    """Remove long per-minute/per-sample arrays that would flood the context window."""
    if isinstance(data, dict):
        return {
            k: drop_series(v, max_len)
            for k, v in data.items()
            if not (isinstance(v, list) and len(v) > max_len)
        }
    if isinstance(data, list):
        return [drop_series(v, max_len) for v in data]
    return data


def pick(record: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: record.get(k) for k in keys if record.get(k) is not None}
