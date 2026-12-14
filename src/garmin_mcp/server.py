"""MCP server that gives Claude read-only access to Garmin Connect health data.

Claude Desktop starts this program and talks to it over stdio (stdin/stdout).
That is why nothing here may print() to stdout: stdout carries the MCP protocol.
Logs go to stderr, which Claude Desktop writes to its log files.

Every tool takes `start_date` and an optional `end_date` (both YYYY-MM-DD):
  - only start_date  -> data for that one day
  - both             -> data for the whole range (inclusive)
"""

import json
import logging
import sys
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectNotFoundError,
    GarminConnectTooManyRequestsError,
)
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .usage import usage_middleware

TOKENSTORE = Path("~/.garminconnect").expanduser()

# Lists longer than this (e.g. a reading every 3 minutes all day) are cut,
# so one answer does not flood Claude's context.
MAX_LIST_ITEMS = 60

logging.basicConfig(stream=sys.stderr, level=logging.INFO)
log = logging.getLogger("garmin-mcp")

mcp = MCPServer(
    name="garmin",
    instructions=(
        "Read-only Garmin Connect health data: weight and body composition, sleep, HRV, "
        "resting heart rate, steps, stress, training readiness, calories, respiration, SpO2 and activities "
        "(hikes, runs, rides, paddling... with distance and heart rate), Body Battery, VO2 max, fitness age, "
        "training status, intensity minutes and personal records, "
        "plus hiking and mountain data: GPS routes, heat/altitude acclimation, hill and endurance scores. "
        "Dates are YYYY-MM-DD. "
        "Values are per day (no minute-by-minute data). Give only start_date for one day, "
        "or start_date and end_date for a range; compare periods by asking for each period."
    ),
    middleware=[usage_middleware],  # writes every tool call to usage.log
)

# --- Garmin client ---------------------------------------------------------
# We log in once (with saved tokens, no password) and reuse the client.
# The lock matters: tools run in worker threads, and two first calls at the
# same time must not both try to log in.
_client: Garmin | None = None
_client_lock = threading.Lock()


def garmin() -> Garmin:
    global _client
    with _client_lock:
        if _client is None:
            if not TOKENSTORE.exists():
                raise ToolError(
                    f"No Garmin tokens in {TOKENSTORE}. Run `uv run garmin-auth` in the garmin-mcp folder first."
                )
            client = Garmin()
            try:
                client.login(str(TOKENSTORE))
            except GarminConnectAuthenticationError as e:
                raise ToolError(
                    f"Garmin tokens no longer work ({e}). Run `uv run garmin-auth --force` to log in again."
                ) from e
            log.info("Logged in to Garmin Connect as %s", client.get_full_name())
            _client = client
        return _client


# --- helpers ---------------------------------------------------------------


def _check_dates(start_date: str, end_date: str | None) -> tuple[str, str | None]:
    """Fail early with a clear message instead of an obscure Garmin error."""
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date) if end_date is not None else None
    except ValueError:
        raise ToolError("Dates must look like YYYY-MM-DD, e.g. 2026-12-01.") from None
    if end is not None:
        if end < start:
            raise ToolError("end_date is before start_date.")
        if end == start:
            end_date = None  # one day: use the single-day call
    return start.isoformat(), end_date


def _compact(data: Any) -> Any:
    """Shorten very long lists inside the Garmin response."""
    if isinstance(data, dict):
        return {k: _compact(v) for k, v in data.items()}
    if isinstance(data, list):
        if len(data) > MAX_LIST_ITEMS and not all(isinstance(x, dict) and "calendarDate" in x for x in data):
            # Long time series inside one day: keep the start, note the cut.
            return [_compact(x) for x in data[:MAX_LIST_ITEMS]] + [f"... {len(data) - MAX_LIST_ITEMS} more items cut"]
        return [_compact(x) for x in data]
    return data


def _out(data: Any, compact: bool = True) -> str:
    if data in (None, [], {}):
        return "No data for this period."
    if compact:
        data = _compact(data)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _fetch(call: Callable[[Garmin], Any], compact: bool = True) -> str:
    """Run one Garmin request and turn its errors into messages Claude can read.

    MCPServer hides the text of unexpected exceptions from the model (they could
    leak internals). A ToolError is "expected": its message is sent to Claude.
    """
    try:
        return _out(call(garmin()), compact)
    except GarminConnectAuthenticationError as e:
        raise ToolError(f"Garmin rejected the login ({e}). Run `uv run garmin-auth --force`.") from e
    except GarminConnectTooManyRequestsError as e:
        raise ToolError("Garmin is rate-limiting requests. Wait a few minutes and try again.") from e
    except GarminConnectNotFoundError:
        return "No data for this period."
    except GarminConnectConnectionError as e:
        raise ToolError(f"Could not reach Garmin Connect: {e}") from e


# --- tools -----------------------------------------------------------------
# The docstring of each function becomes the tool description Claude reads,
# and the type hints become its input schema.


@mcp.tool()
def get_body_composition(start_date: str, end_date: str | None = None) -> str:
    """Weight and body composition (body fat %, muscle mass, bone mass, body water, BMI) from weigh-ins.
    Weights are in grams."""
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: g.get_body_composition(start, end))


@mcp.tool()
def get_sleep(start_date: str, end_date: str | None = None) -> str:
    """Sleep per night: total time, deep/light/REM/awake time (seconds), sleep score, sleep need,
    overnight HRV, resting heart rate, respiration, SpO2, skin temperature, Body Battery change."""
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: g.get_sleep_daily(start, end or start))


@mcp.tool()
def get_steps(start_date: str, end_date: str | None = None) -> str:
    """Total steps, step goal and distance per day."""
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: g.get_daily_steps(start, end or start))


@mcp.tool()
def get_stress(start_date: str, end_date: str | None = None) -> str:
    """Stress per day: overall stress level (0-100) and time spent in low/medium/high stress and rest."""
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: _in_chunks(g.get_daily_stress_stats, start, end or start))


READINESS_FIELDS = (
    "calendarDate", "score", "level", "sleepScore", "recoveryTime", "acuteLoad", "hrvWeeklyAverage",
    "sleepScoreFactorPercent", "recoveryTimeFactorPercent", "acwrFactorPercent", "hrvFactorPercent",
    "sleepHistoryFactorPercent", "stressHistoryFactorPercent",
)


def _readiness_per_day(entries: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Garmin recalculates readiness several times a day (~200 000 tokens for a year).
    Keep one entry per day: the morning one if there is one, else the last; numbers only."""
    by_day: dict[str, dict[str, Any]] = {}
    for e in sorted(entries or [], key=lambda e: e.get("timestamp") or ""):
        day = e.get("calendarDate")
        if by_day.get(day, {}).get("inputContext") != "AFTER_WAKEUP_RESET":
            by_day[day] = e
    return [{k: e.get(k) for k in READINESS_FIELDS if e.get(k) is not None} for _, e in sorted(by_day.items())]


@mcp.tool()
def get_training_readiness(start_date: str, end_date: str | None = None) -> str:
    """Training readiness per day (0-100, the morning score) with its factors in % (sleep, recovery time,
    HRV, acute load, sleep and stress history), recovery time (minutes) and acute load."""
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: _readiness_per_day(g.get_training_readiness_range(start, end or start)))


@mcp.tool()
def get_calories(start_date: str, end_date: str | None = None) -> str:
    """Daily calories burned: active calories (from movement) and resting/BMR calories.
    Total for a day = active + resting."""
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: g.get_calories_daily(start, end or start))


@mcp.tool()
def get_respiration(start_date: str, end_date: str | None = None) -> str:
    """Breathing rate (breaths per minute) per day: average while awake and while asleep."""
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: _in_chunks(g.get_daily_respiration_stats, start, end or start))


SPO2_FIELDS = ("averageSpO2", "lowestSpO2", "avgSleepSpO2", "lastSevenDaysAvgSpO2")

# Garmin has no range call for SpO2, so a range means one request per day.
# The cap keeps one question from sending hundreds of requests (and hitting rate limits).
MAX_SPO2_DAYS = 92


@mcp.tool()
def get_spo2(start_date: str, end_date: str | None = None) -> str:
    """Blood oxygen saturation (SpO2, %) per day: average, lowest, sleep average, 7-day average.
    A range is limited to 92 days; ask for longer periods in parts."""
    start, end = _check_dates(start_date, end_date)
    first, last = date.fromisoformat(start), date.fromisoformat(end or start)
    n_days = (last - first).days + 1
    if n_days > MAX_SPO2_DAYS:
        raise ToolError(f"SpO2 range is {n_days} days; the limit is {MAX_SPO2_DAYS}. Split it into parts.")

    def per_day(g: Garmin) -> list[dict[str, Any]]:
        days = []
        for i in range(n_days):
            day = (first + timedelta(days=i)).isoformat()
            data = g.get_spo2_data(day) or {}
            # Keep the daily numbers, drop the hourly lists: those would be huge over a range.
            summary = {k: data[k] for k in SPO2_FIELDS if data.get(k) is not None}
            days.append({"calendarDate": day, **summary})
        return days

    return _fetch(per_day)


# Fields worth keeping from an activity. A raw activity has ~100 fields.
ACTIVITY_FIELDS = (
    "activityId", "activityName", "startTimeLocal", "duration", "movingDuration",
    "distance", "elevationGain", "elevationLoss", "averageSpeed", "averageHR", "maxHR",
    "calories", "steps", "hrTimeInZone_1", "hrTimeInZone_2", "hrTimeInZone_3",
    "hrTimeInZone_4", "hrTimeInZone_5",
)


def _slim_activity(a: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"type": (a.get("activityType") or {}).get("typeKey")}
    out.update({k: a[k] for k in ACTIVITY_FIELDS if a.get(k) is not None})
    # Friendlier units next to Garmin's raw ones (meters, seconds).
    if "distance" in out:
        out["distance_km"] = round(out["distance"] / 1000, 2)
    if "duration" in out:
        out["duration_min"] = round(out["duration"] / 60, 1)
    return out


def _type_list(g: Garmin) -> list[dict[str, Any]]:
    types = g.get_activity_types()
    return types if isinstance(types, list) else types.get("activityTypes", [])


@mcp.tool()
def get_activity_types() -> str:
    """All Garmin activity type keys and their parent type, e.g. hiking, whitewater_rafting_kayaking,
    kayaking_v2, stand_up_paddleboarding_v2. Use a key as activity_type in get_activities."""
    def build(g: Garmin) -> list[dict[str, Any]]:
        types = _type_list(g)
        key_by_id = {t.get("typeId"): t.get("typeKey") for t in types}
        return [{"type": t.get("typeKey"), "parent": key_by_id.get(t.get("parentTypeId"))} for t in types]

    return _fetch(build, compact=False)


@mcp.tool()
def get_activities(start_date: str, end_date: str | None = None, activity_type: str | None = None) -> str:
    """Recorded activities (workouts): type, start time, distance, duration, elevation gain,
    average/max heart rate, calories and seconds spent in each heart rate zone (hrTimeInZone_1..5).
    Raw units: distance in meters, duration in seconds, speed in m/s; distance_km and duration_min are added.
    activity_type filters by a type key or a parent type key, e.g. hiking, walking, running, cycling,
    swimming, water_sports, whitewater_rafting_kayaking. See get_activity_types for all keys.
    Leave it empty for all types."""
    start, end = _check_dates(start_date, end_date)

    def build(g: Garmin) -> list[dict[str, Any]]:
        last = end or start
        if not activity_type:
            found = g.get_activities_by_date(start, last, None, sortorder="asc")
            return [_slim_activity(a) for a in found]

        key_by_id = {t.get("typeId"): t.get("typeKey") for t in _type_list(g)}

        def matches(a: dict[str, Any]) -> bool:
            t = a.get("activityType") or {}
            return activity_type in (t.get("typeKey"), key_by_id.get(t.get("parentTypeId")))

        # Garmin's own filter knows only some types, so we check the result ourselves.
        # If it found nothing, fetch everything in the period and filter here.
        found = [a for a in g.get_activities_by_date(start, last, activity_type, sortorder="asc") if matches(a)]
        if not found:
            found = [a for a in g.get_activities_by_date(start, last, None, sortorder="asc") if matches(a)]
        return [_slim_activity(a) for a in found]

    return _fetch(build, compact=False)  # every activity counts: never cut this list


# --- more daily health ---------------------------------------------------------


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days + 1


def _in_chunks(fetch: Callable[[str, str], list[Any]], start: str, end: str, days: int = 28) -> list[Any]:
    """Some Garmin endpoints refuse ranges longer than 28 days: ask piece by piece and join."""
    out: list[Any] = []
    piece_start, last = date.fromisoformat(start), date.fromisoformat(end)
    while piece_start <= last:
        piece_end = min(piece_start + timedelta(days=days - 1), last)
        out.extend(fetch(piece_start.isoformat(), piece_end.isoformat()) or [])
        piece_start = piece_end + timedelta(days=1)
    return out


@mcp.tool()
def get_body_battery(start_date: str, end_date: str | None = None) -> str:
    """Body Battery energy level (0-100) per day: lowest and highest value."""
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: _in_chunks(g.get_daily_body_battery_stats, start, end or start))


@mcp.tool()
def get_heart_rate(start_date: str, end_date: str | None = None) -> str:
    """Heart rate per day: resting, minimum and maximum (bpm)."""
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: _in_chunks(g.get_daily_heart_rate_stats, start, end or start))


@mcp.tool()
def get_intensity_minutes(start_date: str, end_date: str | None = None, by_week: bool = False) -> str:
    """Moderate and vigorous intensity minutes and the weekly goal (WHO recommends 150 min a week;
    Garmin counts vigorous minutes double). by_week=true returns weekly totals instead of daily."""
    start, end = _check_dates(start_date, end_date)
    if by_week:
        return _fetch(lambda g: g.get_weekly_intensity_minutes(start, end or start))
    return _fetch(lambda g: _in_chunks(g.get_daily_intensity_minutes_stats, start, end or start))


@mcp.tool()
def get_lifetime_totals() -> str:
    """Totals since the Garmin account started: distance, steps, calories, active days and more."""
    return _fetch(lambda g: g.get_lifetime_totals())


# --- fitness and training ----------------------------------------------------


@mcp.tool()
def get_vo2max(start_date: str, end_date: str | None = None) -> str:
    """VO2 max (ml/kg/min), the main endurance indicator, for running (generic) and cycling.
    One day returns the latest value as of that day; a range returns how it changed
    (one value per measurement date)."""
    start, end = _check_dates(start_date, end_date)
    if end is None:
        return _fetch(lambda g: g.get_max_metrics_latest(start))

    def history(g: Garmin) -> Any:
        data = g.get_max_metrics_range(start, end)
        if data:
            return data
        # Fallback: ask "latest as of" at evenly spaced dates (at most 60 requests),
        # keep each measurement once.
        n = _days(start, end)
        step = max(7, -(-n // 60))
        seen: dict[str, Any] = {}
        first = date.fromisoformat(start)
        for i in list(range(0, n, step)) + [n - 1]:
            latest = g.get_max_metrics_latest((first + timedelta(days=i)).isoformat()) or {}
            for sport in ("generic", "cycling"):
                m = latest.get(sport)
                if m and m.get("calendarDate", "") >= start:
                    seen[f"{sport}:{m['calendarDate']}"] = {
                        "sport": "running" if sport == "generic" else sport,
                        "calendarDate": m["calendarDate"],
                        "vo2Max": m.get("vo2MaxPreciseValue") or m.get("vo2MaxValue"),
                    }
        return sorted(seen.values(), key=lambda x: x["calendarDate"])

    return _fetch(history, compact=False)


@mcp.tool()
def get_fitness_age(start_date: str, end_date: str | None = None) -> str:
    """Fitness age compared with real age. One day returns the components (BMI/body fat,
    resting heart rate, vigorous minutes) and what would lower it; a range returns daily history."""
    start, end = _check_dates(start_date, end_date)
    if end is None:
        return _fetch(lambda g: g.get_fitness_age_details(start))
    return _fetch(lambda g: _in_chunks(g.get_fitness_age_daily, start, end))


@mcp.tool()
def get_training_status(start_date: str, end_date: str | None = None) -> str:
    """Training status (productive, maintaining, overreaching, detraining...) and training load.
    One day also returns the 4-week load balance (low/high aerobic, anaerobic);
    a range returns weekly status and load history."""
    start, end = _check_dates(start_date, end_date)
    if end is None:
        return _fetch(
            lambda g: {
                "status": g.get_daily_training_status(start),
                "load_balance_4_weeks": g.get_training_four_week_load_balance(start),
            }
        )
    return _fetch(lambda g: g.get_weekly_training_status(start, end))


@mcp.tool()
def get_heart_rate_zones() -> str:
    """The user's heart rate zone limits (bpm) for each sport profile. Use with hrTimeInZone_1..5 from activities."""
    return _fetch(lambda g: g.get_heart_rate_zones())


@mcp.tool()
def get_activity_totals(start_date: str, end_date: str, metric: str = "distance") -> str:
    """Totals over a period grouped by activity type, computed by Garmin in one request.
    metric: distance (meters), duration (seconds), movingDuration (seconds) or elevationGain (meters)."""
    if metric not in ("distance", "duration", "movingDuration", "elevationGain"):
        raise ToolError("metric must be distance, duration, movingDuration or elevationGain.")
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: g.get_progress_summary_between_dates(start, end or start, metric))


# --- records ------------------------------------------------------------


@mcp.tool()
def get_personal_records() -> str:
    """Personal records. For running, typeId 1=1 km, 2=1 mile, 3=5 km, 4=10 km, 5=half marathon,
    6=marathon, 7=longest run (meters). Each record has the activity and date it was set."""
    def build(g: Garmin) -> dict[str, Any]:
        records = g.get_personal_record() or []
        used = {r.get("typeId") for r in records}
        types = [
            {"id": t.get("id"), "key": t.get("key"), "sport": t.get("sport")}
            for t in g.get_personal_record_types() or []
            if t.get("id") in used
        ]
        keep = ("typeId", "activityId", "activityName", "activityType", "activityStartDateTimeLocalFormatted", "value")
        return {"records": [{k: r.get(k) for k in keep} for r in records], "record_types": types}

    return _fetch(build)


# --- single activity ---------------------------------------------------------


@mcp.tool()
def get_activity_details(activity_id: str) -> str:
    """Details of one activity (take activity_id from get_activities): full summary, laps/splits
    (distance, time, pace, heart rate, elevation per lap), time in each heart rate zone and the weather."""
    return _fetch(
        lambda g: {
            "summary": g.get_activity(activity_id),
            "splits": g.get_activity_splits(activity_id),
            "hr_time_in_zones": g.get_activity_hr_in_timezones(activity_id),
            "weather": g.get_activity_weather(activity_id),
        }
    )


# --- hiking, mountains, paddling ---------------------------------------------


def _thin(points: list[Any], max_points: int) -> list[Any]:
    """Keep max_points evenly spread points, always including the first and the last."""
    if len(points) <= max_points:
        return points
    step = (len(points) - 1) / (max_points - 1)
    return [points[round(i * step)] for i in range(max_points)]


@mcp.tool()
def get_activity_route(activity_id: str, max_points: int = 300) -> str:
    """GPS route of one activity for a map and elevation/heart rate profile.
    Points are [latitude, longitude, elevation_m, distance_km, heart_rate_bpm] (a value may be null),
    evenly spread, max_points of them (default 300, at most 2000). Take activity_id from get_activities."""
    max_points = max(2, min(max_points, 2000))

    def build(g: Garmin) -> dict[str, Any]:
        # 1st choice: the chart data of the activity, already thinned by Garmin to max_points rows.
        details = g.get_activity_details(activity_id, maxchart=max_points, maxpoly=0) or {}
        index = {d.get("key"): d.get("metricsIndex") for d in details.get("metricDescriptors") or []}

        def value(row: list[Any], key: str, digits: int) -> Any:
            i = index.get(key)
            v = row[i] if i is not None and i < len(row) else None
            return round(v, digits) if isinstance(v, (int, float)) else None

        points = []
        if "directLatitude" in index and "directLongitude" in index:
            for r in details.get("activityDetailMetrics") or []:
                row = r.get("metrics") or []
                lat, lon = value(row, "directLatitude", 5), value(row, "directLongitude", 5)
                if lat is None or lon is None:
                    continue
                dist = value(row, "sumDistance", 0)
                points.append([
                    lat, lon,
                    value(row, "directElevation", 0),
                    round(dist / 1000, 2) if dist is not None else None,
                    value(row, "directHeartRate", 0),
                ])
        if not points:
            # 2nd choice: the full GPS track, points are [timestamp_ms, lat, lon] only.
            full = g.get_activity_polyline_full_resolution(activity_id) or {}
            points = [[round(p[1], 5), round(p[2], 5), None, None, None] for p in full.get("polyline") or [] if len(p) >= 3]
        if not points:
            return {}
        points = _thin(points, max_points)
        lats, lons = [p[0] for p in points], [p[1] for p in points]
        return {
            "bounds": {"minLat": min(lats), "maxLat": max(lats), "minLon": min(lons), "maxLon": max(lons)},
            "point_format": "[lat, lon, elevation_m, distance_km, heart_rate_bpm]",
            "points": points,
        }

    return _fetch(build, compact=False)  # the list is already thinned


@mcp.tool()
def get_acclimation(start_date: str, end_date: str | None = None) -> str:
    """Heat and altitude acclimation (%), and the altitude it was measured for.
    One day returns the latest state; a range returns daily history."""
    start, end = _check_dates(start_date, end_date)
    if end is None:
        return _fetch(lambda g: g.get_heat_altitude_acclimation(start))
    return _fetch(lambda g: g.get_heat_altitude_acclimation_range(start, end))


@mcp.tool()
def get_hill_score(start_date: str, end_date: str | None = None) -> str:
    """Hill score (1-100): overall score plus its strength and endurance parts.
    A range returns the days that have a score, the period average and maximum."""
    start, end = _check_dates(start_date, end_date)
    if end is None:
        return _fetch(lambda g: g.get_hill_score(start))

    def slim(g: Garmin) -> dict[str, Any]:
        data = g.get_hill_score(start, end) or {}
        keys = ("calendarDate", "overallScore", "strengthScore", "enduranceScore", "vo2MaxPreciseValue")
        days = [
            {k: d[k] for k in keys if d.get(k) is not None}
            for d in data.get("hillScoreDTOList") or []
            if d.get("overallScore") is not None
        ]
        return {"maxScore": data.get("maxScore"), "periodAvgScore": data.get("periodAvgScore"), "days": days}

    return _fetch(slim, compact=False)


@mcp.tool()
def get_endurance_score(start_date: str, end_date: str | None = None, aggregation: str = "weekly") -> str:
    """Endurance score: overall endurance from all activities, with its level (e.g. trained, well-trained).
    One day returns exact values; a range returns values per week (aggregation=weekly) or per day (daily)."""
    if aggregation not in ("weekly", "daily"):
        raise ToolError("aggregation must be weekly or daily.")
    start, end = _check_dates(start_date, end_date)
    return _fetch(lambda g: g.get_endurance_score(start, end, aggregation))


def main() -> None:
    # run() uses stdio by default: Claude Desktop starts us and talks via stdin/stdout.
    mcp.run()


if __name__ == "__main__":
    main()
