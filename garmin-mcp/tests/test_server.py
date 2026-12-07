import base64
import json

import pytest
from fastmcp import Client
from fastmcp.server.auth import AccessToken, AuthContext

from garmin_mcp import tools
from garmin_mcp.auth import make_allowlist_check
from garmin_mcp.config import Settings
from garmin_mcp.garmin import drop_series, seed_tokenstore
from garmin_mcp.server import build_server


class FakeGarmin:
    def get_user_summary(self, d):
        return {"calendarDate": d, "totalSteps": 1234}

    def get_activities_by_date(self, s, e, t):
        return [
            {
                "activityId": 1,
                "activityType": {"typeKey": "running"},
                "distance": 5000.0,
                "noise": "x" * 10,
            }
        ]

    def get_sleep_data(self, d):
        return {"dailySleepDTO": {"sleepTimeSeconds": 28000}, "sleepMovement": list(range(500))}


class FakeSession:
    async def call(self, fn):
        return fn(FakeGarmin())


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.setattr("garmin_mcp.server.GarminSession", lambda _p: FakeSession())
    monkeypatch.setenv("GARMINTOKENS", str(tmp_path))
    return build_server(Settings(), "stdio")


async def test_tools_listed_and_read_only(server):
    async with Client(server) as c:
        listed = await c.list_tools()
    names = {t.name for t in listed}
    assert {"daily_summary", "list_activities", "sleep", "activity_details"} <= names
    assert all(t.annotations.read_only_hint for t in listed)


async def test_list_activities_slims(server):
    async with Client(server) as c:
        res = await c.call_tool("list_activities", {"start": "2026-12-01", "end": "2026-12-02"})
    row = res.data[0]
    assert row == {"activityId": 1, "activityType": "running", "distance": 5000.0}


async def test_sleep_drops_series(server):
    async with Client(server) as c:
        res = await c.call_tool("sleep", {"date": "2026-12-01"})
    assert "sleepMovement" not in res.structured_content
    assert res.structured_content["dailySleepDTO"]["sleepTimeSeconds"] == 28000


def test_range_limits():
    with pytest.raises(ValueError):
        tools._range("2026-01-01", "2026-12-01")
    with pytest.raises(ValueError):
        tools._range("2026-12-02", "2026-12-01")


def test_drop_series_nested():
    assert drop_series({"a": {"b": list(range(100)), "c": 1}}) == {"a": {"c": 1}}


def _ctx(sub, login):
    tok = AccessToken(token="t", client_id=sub, scopes=[], claims={"sub": sub, "login": login})
    return AuthContext(token=tok, component=None)


def test_allowlist(monkeypatch):
    monkeypatch.setenv("ALLOWED_GITHUB_USER_IDS", "42")
    check = make_allowlist_check(Settings())
    assert check(_ctx("42", "me"))
    assert not check(_ctx("43", "me"))
    assert not check(AuthContext(token=None, component=None))


def test_http_refuses_without_auth(monkeypatch):
    for k in ("GITHUB_CLIENT_ID", "ALLOW_UNAUTHENTICATED"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(SystemExit):
        build_server(Settings(), "http")


def test_http_refuses_without_allowlist(monkeypatch):
    monkeypatch.setenv("GITHUB_CLIENT_ID", "id")
    monkeypatch.setenv("GITHUB_CLIENT_SECRET", "secret")
    monkeypatch.setenv("BASE_URL", "https://example.test")
    monkeypatch.setenv("JWT_SIGNING_KEY", "k" * 32)
    monkeypatch.delenv("ALLOWED_GITHUB_USER_IDS", raising=False)
    monkeypatch.delenv("ALLOWED_GITHUB_LOGINS", raising=False)
    with pytest.raises(SystemExit):
        build_server(Settings(), "http")


def test_seed_tokenstore(tmp_path):
    blob = base64.b64encode(
        json.dumps({"di_token": "a", "di_refresh_token": "b", "di_client_id": "c"}).encode()
    ).decode()
    seed_tokenstore(str(tmp_path / "tok"), blob)
    files = list((tmp_path / "tok").iterdir())
    assert files and oct(files[0].stat().st_mode)[-3:] == "600"
