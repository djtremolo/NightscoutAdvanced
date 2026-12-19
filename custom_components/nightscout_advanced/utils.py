"""Nightscout util functions."""

from datetime import datetime
import hashlib
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.const import UnitOfBloodGlucoseConcentration
from homeassistant.util import dt as dt_util


def get_path(data: dict[str, Any] | None, path: str) -> Any:
    """Return a value from a dotted JSON path."""
    value: Any = data
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            return None
        value = value[key]
    return value


def first_path_value(data: dict[str, Any] | None, *paths: str) -> Any:
    """Return the first present value from dotted JSON paths."""
    for path in paths:
        if (value := get_path(data, path)) is not None:
            return value
    return None


def nightscout_datetime(value: Any) -> datetime | None:
    """Return a Nightscout date value as a UTC datetime."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 100_000_000_000:
            timestamp /= 1000
        return dt_util.utc_from_timestamp(timestamp)
    if isinstance(value, str):
        return dt_util.parse_datetime(value)
    return None


def suggested_basal_value(properties: dict[str, Any] | None) -> Any:
    """Return the APS suggested basal, retaining the current rate when omitted."""
    suggestion = get_path(properties, "openaps.lastSuggested")
    if not isinstance(suggestion, dict):
        return None
    if (rate := suggestion.get("rate")) is not None:
        return rate
    return get_path(properties, "basal.current.totalbasal")


def prediction_sensor_value(
    status: dict[str, Any] | None,
    profiles: list[dict[str, Any]] | None,
    *,
    minutes: int,
    deviation: bool = False,
) -> float | None:
    """Return a prediction for use as a sensor description callback."""
    return prediction_value(status, minutes, deviation)


def prediction_value(
    status: dict[str, Any] | None, minutes: int, deviation: bool = False
) -> float | None:
    """Return IOB/ZT prediction average or signed deviation at a horizon."""
    index = minutes // 5
    iob_values = get_path(status, "openaps.suggested.predBGs.IOB")
    zero_temp_values = get_path(status, "openaps.suggested.predBGs.ZT")
    if not isinstance(iob_values, list) or not isinstance(zero_temp_values, list):
        return None
    if index >= len(iob_values) or index >= len(zero_temp_values):
        return None
    iob_value = iob_values[index]
    zero_temp_value = zero_temp_values[index]
    if not isinstance(iob_value, (int, float)) or not isinstance(
        zero_temp_value, (int, float)
    ):
        return None
    if deviation:
        return float(iob_value) - float(zero_temp_value)
    return (float(iob_value) + float(zero_temp_value)) / 2


def is_zero_temp_basal(properties: dict[str, Any] | None) -> bool:
    """Return whether calculated properties report an active zero temp basal."""
    treatment = get_path(properties, "basal.current.treatment")
    if not isinstance(treatment, dict):
        return False
    event_type = str(treatment.get("eventType", "")).lower()
    return (
        "basal" in event_type
        and treatment.get("rate") == 0
        and treatment.get("absolute", treatment.get("rate")) == 0
    )


def glucose_value(
    value: float | None, unit: UnitOfBloodGlucoseConcentration
) -> float | None:
    """Convert a Nightscout mg/dL value to the configured display unit."""
    if value is None:
        return None
    if unit == UnitOfBloodGlucoseConcentration.MILLIMOLE_PER_LITER:
        return float(value) / 18.0
    return value


def _profile_definition_at(
    profiles: list[dict[str, Any]] | None, now: datetime
) -> dict[str, Any] | None:
    """Return the profile definition active at the given time."""
    if not profiles:
        return None
    candidates: list[tuple[datetime, dict[str, Any]]] = []
    for profile in profiles:
        start_date = dt_util.parse_datetime(profile.get("startDate", ""))
        if start_date is not None and start_date <= now:
            candidates.append((start_date, profile))
    if candidates:
        return max(candidates, key=lambda item: item[0])[1]
    return profiles[-1] if profiles else None


def profile_schedule_value(
    profiles: list[dict[str, Any]] | None,
    schedule_name: str,
    now: datetime | None = None,
) -> float | None:
    """Return the current value from the default profile schedule."""
    if (
        profile_definition := _profile_definition_at(profiles, now or dt_util.now())
    ) is None:
        return None
    store = profile_definition.get("store")
    if not isinstance(store, dict) or not store:
        return None
    default_profile_name = profile_definition.get("defaultProfile")
    profile = store.get(default_profile_name) or next(iter(store.values()))
    if not isinstance(profile, dict):
        return None
    schedule = profile.get(schedule_name)
    if not isinstance(schedule, list) or not schedule:
        return None

    try:
        profile_timezone = ZoneInfo(profile.get("timezone", "UTC"))
    except KeyError:
        profile_timezone = ZoneInfo("UTC")
    local_now = (now or dt_util.now()).astimezone(profile_timezone)
    seconds_since_midnight = (
        local_now.hour * 3600 + local_now.minute * 60 + local_now.second
    )

    selected: dict[str, Any] | None = None
    for entry in sorted(schedule, key=lambda item: item.get("timeAsSeconds", 0)):
        entry_time = entry.get("timeAsSeconds")
        if entry_time is None:
            hours, minutes = entry.get("time", "00:00").split(":")
            entry_time = int(hours) * 3600 + int(minutes) * 60
        if int(entry_time) <= seconds_since_midnight:
            selected = entry
    selected = selected or schedule[0]
    try:
        return float(selected["value"])
    except KeyError, TypeError, ValueError:
        return None


def profile_target(
    profiles: list[dict[str, Any]] | None, now: datetime | None = None
) -> float | None:
    """Return the midpoint of the current profile target range."""
    low = profile_schedule_value(profiles, "target_low", now)
    high = profile_schedule_value(profiles, "target_high", now)
    if low is None or high is None:
        return None
    return (low + high) / 2


def hash_from_url(url: str) -> str:
    """Hash url to create a unique ID."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()
