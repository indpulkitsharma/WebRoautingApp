"""Reusable conversion, validation, and ETA helpers for routing."""

import math
from datetime import datetime, timedelta

from .exceptions import InvalidCoordinatesError

METERS_PER_MILE = 1609.344
COORDINATE_EQUALITY_TOLERANCE_DEGREES = 0.0001


def meters_to_miles(meters: int | float) -> float:
    """Convert a non-negative distance in meters to miles rounded to 2 decimals."""
    if isinstance(meters, bool) or not isinstance(meters, (int, float)) or not math.isfinite(meters):
        raise ValueError("Distance in meters must be a finite number.")
    if meters < 0:
        raise ValueError("Distance in meters cannot be negative.")
    return round(float(meters) / METERS_PER_MILE, 2)


def format_duration(seconds: int | float) -> str:
    """Format a non-negative duration in seconds into readable hours and minutes."""
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds):
        raise ValueError("Duration in seconds must be a finite number.")
    if seconds < 0:
        raise ValueError("Duration in seconds cannot be negative.")

    total_minutes = int(round(float(seconds) / 60))
    if total_minutes == 0:
        return "less than 1 minute" if seconds > 0 else "0 minutes"

    hours, minutes = divmod(total_minutes, 60)
    parts: list[str] = []

    if hours > 0:
        parts.append(f"{hours} {'hour' if hours == 1 else 'hours'}")
    if minutes > 0:
        parts.append(f"{minutes} {'minute' if minutes == 1 else 'minutes'}")

    return " ".join(parts)


def calculate_estimated_arrival(departure_dt: datetime, duration_seconds: int | float) -> str:
    """
    Calculate the ISO 8601 estimated arrival timestamp from departure time
    and route duration, preserving the departure datetime's timezone offset.
    """
    if not isinstance(departure_dt, datetime):
        raise ValueError("departure_dt must be a datetime instance.")
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, (int, float)) or not math.isfinite(duration_seconds):
        raise ValueError("Duration in seconds must be a finite number.")
    if duration_seconds < 0:
        raise ValueError("Duration in seconds cannot be negative.")

    arrival_dt = departure_dt + timedelta(seconds=int(round(float(duration_seconds))))
    return arrival_dt.isoformat()


def validate_coordinates(latitude: int | float, longitude: int | float) -> tuple[float, float]:
    """Validate latitude (-90..90) and longitude (-180..180) as finite floats."""
    if (
        isinstance(latitude, bool)
        or isinstance(longitude, bool)
        or not isinstance(latitude, (int, float))
        or not isinstance(longitude, (int, float))
    ):
        raise InvalidCoordinatesError("Latitude and longitude must be numeric values.")

    lat = float(latitude)
    lon = float(longitude)

    if not math.isfinite(lat) or not math.isfinite(lon):
        raise InvalidCoordinatesError("Latitude and longitude must be finite numbers.")
    if not (-90.0 <= lat <= 90.0):
        raise InvalidCoordinatesError("Latitude must be between -90 and 90 degrees.")
    if not (-180.0 <= lon <= 180.0):
        raise InvalidCoordinatesError("Longitude must be between -180 and 180 degrees.")

    return lat, lon


def are_coordinates_equal(
    origin_lat: float,
    origin_lon: float,
    dest_lat: float,
    dest_lon: float,
    tolerance_degrees: float = COORDINATE_EQUALITY_TOLERANCE_DEGREES,
) -> bool:
    """Return True if two coordinate pairs represent effectively the same location."""
    return (
        abs(origin_lat - dest_lat) <= tolerance_degrees
        and abs(origin_lon - dest_lon) <= tolerance_degrees
    )
