"""Read-only Garmin tools.

The set is deliberately curated: Garmin exposes hundreds of endpoints, and
every extra tool costs context in every Claude conversation. Nothing here
writes to Garmin.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any

from fastmcp import FastMCP
from mcp_types import ToolAnnotations
from pydantic import Field

from .garmin import GarminSession, drop_series, pick

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True, idempotent_hint=True)
MAX_RANGE_DAYS = 92

Day = Annotated[
    str | None,
    Field(description="Date as YYYY-MM-DD in your local time. Defaults to today."),
]
Start = Annotated[str, Field(description="Start date, YYYY-MM-DD (inclusive).")]
End = Annotated[
    str | None, Field(description="End date, YYYY-MM-DD (inclusive). Defaults to today.")
]

ACTIVITY_FIELDS = (
    "activityId",
    "activityName",
    "startTimeLocal",
    "activityType",
    "distance",
    "duration",
    "movingDuration",
    "elevationGain",
    "averageSpeed",
    "averageHR",
    "maxHR",
    "calories",
    "aerobicTrainingEffect",
    "anaerobicTrainingEffect",
    "trainingEffectLabel",
    "activityTrainingLoad",
    "vO2MaxValue",
    "averageRunningCadenceInStepsPerMinute",
    "avgPower",
    "normPower",
    "averageSwolf",
    "locationName",
)


def _day(value: str | None) -> str:
    if not value:
        return dt.date.today().isoformat()
    return dt.date.fromisoformat(value).isoformat()


def _range(start: str, end: str | None) -> tuple[str, str]:
    s = dt.date.fromisoformat(start)
    e = dt.date.fromisoformat(end) if end else dt.date.today()
    if e < s:
        raise ValueError("end date is before start date")
    if (e - s).days > MAX_RANGE_DAYS:
        raise ValueError(f"range is limited to {MAX_RANGE_DAYS} days per call")
    return s.isoformat(), e.isoformat()


def _slim_activity(a: dict[str, Any]) -> dict[str, Any]:
    out = pick(a, ACTIVITY_FIELDS)
    if isinstance(out.get("activityType"), dict):
        out["activityType"] = out["activityType"].get("typeKey")
    return out


def register(mcp: FastMCP, garmin: GarminSession) -> None:
    @mcp.tool(annotations=READ_ONLY)
    async def daily_summary(date: Day = None) -> dict:
        """Steps, calories, distance, floors, intensity minutes, resting HR, stress and
        Body Battery for one day."""
        d = _day(date)
        return await garmin.call(lambda g: g.get_user_summary(d))

    @mcp.tool(annotations=READ_ONLY)
    async def sleep(date: Day = None) -> dict:
        """Sleep for the night ending on `date`: stages, duration, sleep score, SpO2,
        respiration and overnight HRV/stress summary. Per-minute series are omitted."""
        d = _day(date)
        return drop_series(await garmin.call(lambda g: g.get_sleep_data(d)))

    @mcp.tool(annotations=READ_ONLY)
    async def hrv(date: Day = None) -> dict | None:
        """Overnight heart-rate variability: last-night average, weekly average, baseline
        and status."""
        d = _day(date)
        return drop_series(await garmin.call(lambda g: g.get_hrv_data(d)))

    @mcp.tool(annotations=READ_ONLY)
    async def heart_rate(date: Day = None) -> dict:
        """Resting, min and max heart rate for a day (intraday samples omitted)."""
        d = _day(date)
        return drop_series(await garmin.call(lambda g: g.get_heart_rates(d)))

    @mcp.tool(annotations=READ_ONLY)
    async def stress(date: Day = None) -> dict:
        """Average and max stress plus time in each stress level for a day."""
        d = _day(date)
        return drop_series(await garmin.call(lambda g: g.get_stress_data(d)))

    @mcp.tool(annotations=READ_ONLY)
    async def body_battery(start: Start, end: End = None) -> list[dict]:
        """Daily Body Battery charged/drained and highs/lows over a date range."""
        s, e = _range(start, end)
        return drop_series(await garmin.call(lambda g: g.get_body_battery(s, e)))

    @mcp.tool(annotations=READ_ONLY)
    async def training_readiness(date: Day = None) -> list[dict]:
        """Training readiness score and its contributing factors (sleep, recovery time,
        HRV, acute load, stress history)."""
        d = _day(date)
        return await garmin.call(lambda g: g.get_training_readiness(d))

    @mcp.tool(annotations=READ_ONLY)
    async def training_status(date: Day = None) -> dict:
        """Training status, acute/chronic load, load focus and VO2 max trend."""
        d = _day(date)
        return await garmin.call(lambda g: g.get_training_status(d))

    @mcp.tool(annotations=READ_ONLY)
    async def max_metrics(date: Day = None) -> dict:
        """VO2 max (running/cycling) and fitness age as of a date."""
        d = _day(date)
        return await garmin.call(lambda g: g.get_max_metrics(d))

    @mcp.tool(annotations=READ_ONLY)
    async def daily_steps(start: Start, end: End = None) -> list[dict]:
        """Total steps, distance and step goal per day over a date range."""
        s, e = _range(start, end)
        return await garmin.call(lambda g: g.get_daily_steps(s, e))

    @mcp.tool(annotations=READ_ONLY)
    async def body_composition(start: Start, end: End = None) -> dict:
        """Weight, BMI, body fat and muscle mass entries over a date range."""
        s, e = _range(start, end)
        return await garmin.call(lambda g: g.get_body_composition(s, e))

    @mcp.tool(annotations=READ_ONLY)
    async def list_activities(
        start: Start,
        end: End = None,
        activity_type: Annotated[
            str | None,
            Field(
                description="Optional Garmin type key, e.g. running, cycling, "
                "lap_swimming, strength_training, hiking."
            ),
        ] = None,
    ) -> list[dict]:
        """Activities in a date range with headline metrics (distance in metres, duration
        in seconds, speed in m/s). Use `activity_details` for splits."""
        s, e = _range(start, end)
        rows = await garmin.call(lambda g: g.get_activities_by_date(s, e, activity_type))
        return [_slim_activity(a) for a in rows or []]

    @mcp.tool(annotations=READ_ONLY)
    async def activity_details(
        activity_id: Annotated[int, Field(description="activityId from list_activities.")],
        include_splits: bool = True,
    ) -> dict:
        """Summary of one activity, optionally with lap/split data."""
        aid = str(activity_id)
        summary = drop_series(await garmin.call(lambda g: g.get_activity(aid)))
        out: dict[str, Any] = {"summary": summary}
        if include_splits:
            splits = await garmin.call(lambda g: g.get_activity_splits(aid))
            out["laps"] = (splits or {}).get("lapDTOs", splits)
        return out

    @mcp.tool(annotations=READ_ONLY)
    async def race_predictions() -> dict:
        """Current predicted 5K, 10K, half-marathon and marathon times (seconds)."""
        return await garmin.call(lambda g: g.get_race_predictions())

    @mcp.tool(annotations=READ_ONLY)
    async def personal_records() -> Any:
        """Personal records (fastest distances, longest run/ride, most steps, etc.)."""
        return await garmin.call(lambda g: g.get_personal_record())
