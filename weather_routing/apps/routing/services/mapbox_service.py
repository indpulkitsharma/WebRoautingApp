"""Reusable Mapbox Directions API client and route generation orchestrator."""

import logging
from datetime import datetime
from typing import Any

import requests
from django.conf import settings

from ..exceptions import (
    MapboxAuthenticationError,
    MapboxConfigurationError,
    MapboxConnectionError,
    MapboxResponseError,
    MapboxTimeoutError,
    NoRouteFoundError,
    SameOriginDestinationError,
)
from ..utils import (
    are_coordinates_equal,
    calculate_estimated_arrival,
    format_duration,
    meters_to_miles,
    validate_coordinates,
)
from .geocoding_service import GeocodingService

logger = logging.getLogger(__name__)


class MapboxRoutingService:
    """
    Retrieves up to three alternative driving routes from the Mapbox Directions API.

    Note:
        Uses Mapbox's standard `mapbox/driving` profile, which does not model
        commercial truck weight, height, or hazmat restrictions.
    """

    def __init__(
        self,
        access_token: str | None = None,
        base_url: str | None = None,
        timeout_seconds: int | None = None,
        max_routes: int | None = None,
        session: requests.Session | None = None,
    ):
        self.access_token = (
            access_token if access_token is not None else settings.MAPBOX_ACCESS_TOKEN
        ).strip()
        self.base_url = (base_url or settings.MAPBOX_DIRECTIONS_BASE_URL).rstrip("/")
        self.timeout_seconds = (
            timeout_seconds if timeout_seconds is not None else settings.MAPBOX_REQUEST_TIMEOUT_SECONDS
        )
        self.max_routes = (
            max_routes if max_routes is not None else settings.MAPBOX_MAX_ALTERNATIVE_ROUTES
        )
        self.session = session or requests.Session()

    def _ensure_token_configured(self) -> None:
        if not self.access_token:
            logger.error("MAPBOX_ACCESS_TOKEN is missing.")
            raise MapboxConfigurationError("Mapbox API access token is not configured.")

    def get_routes(
        self,
        origin_coords: tuple[float, float],
        destination_coords: tuple[float, float],
        departure_datetime: datetime,
    ) -> list[dict[str, Any]]:
        """
        Fetch actual route alternatives from Mapbox Directions API.

        Args:
            origin_coords: (latitude, longitude) tuple
            destination_coords: (latitude, longitude) tuple
            departure_datetime: timezone-aware or naive departure datetime

        Returns:
            List of 1 to `max_routes` normalized route dictionaries.
        """
        origin_lat, origin_lon = validate_coordinates(origin_coords[0], origin_coords[1])
        dest_lat, dest_lon = validate_coordinates(destination_coords[0], destination_coords[1])

        if are_coordinates_equal(origin_lat, origin_lon, dest_lat, dest_lon):
            raise SameOriginDestinationError()

        self._ensure_token_configured()

        # Mapbox Directions API expects coordinates in `longitude,latitude` order.
        coordinates_path = f"{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
        url = f"{self.base_url}/{coordinates_path}"
        params = {
            "alternatives": "true",
            "geometries": "geojson",
            "overview": "full",
            "steps": "false",
            "access_token": self.access_token,
        }

        try:
            response = self.session.get(
                url,
                params=params,
                timeout=self.timeout_seconds,
            )
        except requests.Timeout:
            logger.warning("Mapbox directions request timed out.")
            raise MapboxTimeoutError("Route calculation request timed out. Please try again.")
        except requests.RequestException as exc:
            # Log only the exception class name so query strings containing tokens never appear in logs.
            logger.error("Mapbox directions connection error (%s).", exc.__class__.__name__)
            raise MapboxConnectionError("Unable to reach the routing service.")

        self._check_response_status(response)

        try:
            payload = response.json()
        except ValueError:
            logger.error("Mapbox directions returned non-JSON payload.")
            raise MapboxResponseError("Routing service returned invalid JSON.")

        return self._parse_routes(payload, departure_datetime=departure_datetime)

    def _check_response_status(self, response: requests.Response) -> None:
        if response.status_code in (401, 403):
            logger.error("Mapbox directions authentication failed (HTTP %s).", response.status_code)
            raise MapboxAuthenticationError("Mapbox authentication failed. Verify server credentials.")
        if response.status_code == 422:
            raise NoRouteFoundError("No drivable route could be computed for the provided coordinates.")
        if response.status_code != 200:
            logger.error("Mapbox directions returned HTTP %s.", response.status_code)
            raise MapboxResponseError("Routing service returned an unexpected error.")

    def _parse_routes(self, payload: Any, departure_datetime: datetime) -> list[dict[str, Any]]:
        if not isinstance(payload, dict):
            raise MapboxResponseError("Routing service returned an unexpected format.")

        api_code = payload.get("code")
        if api_code in ("NoRoute", "NoSegment"):
            raise NoRouteFoundError()
        if api_code and api_code != "Ok":
            logger.error("Mapbox directions returned error code: %s.", api_code)
            raise MapboxResponseError("Routing service could not complete the request.")

        raw_routes = payload.get("routes")
        if not isinstance(raw_routes, list):
            raise MapboxResponseError("Routing response is missing routes data.")
        if not raw_routes:
            raise NoRouteFoundError()

        # Use only actual routes returned by Mapbox (never fabricate alternatives).
        normalized_routes: list[dict[str, Any]] = []
        for index, raw_route in enumerate(raw_routes[: self.max_routes], start=1):
            normalized_routes.append(
                self._normalize_route(raw_route, index=index, departure_datetime=departure_datetime)
            )

        return normalized_routes

    def _normalize_route(
        self,
        raw_route: Any,
        index: int,
        departure_datetime: datetime,
    ) -> dict[str, Any]:
        if not isinstance(raw_route, dict):
            raise MapboxResponseError("Routing entry returned an unexpected format.")

        distance_meters = raw_route.get("distance")
        duration_seconds = raw_route.get("duration")
        geometry = raw_route.get("geometry")

        if distance_meters is None or duration_seconds is None or not isinstance(geometry, dict):
            raise MapboxResponseError("Routing entry is missing required distance, duration, or geometry.")

        coordinates = geometry.get("coordinates")
        if geometry.get("type") != "LineString" or not isinstance(coordinates, list):
            raise MapboxResponseError("Routing geometry must be a valid GeoJSON LineString.")

        try:
            distance_miles = meters_to_miles(distance_meters)
            duration_sec_int = int(round(float(duration_seconds)))
            duration_text = format_duration(duration_seconds)
            estimated_arrival = calculate_estimated_arrival(departure_datetime, duration_seconds)
        except ValueError:
            raise MapboxResponseError("Routing entry contains invalid distance or duration values.")

        summary = self._build_route_summary(raw_route, index=index, distance_miles=distance_miles)

        return {
            "route_id": f"route_{index}",
            "distance_miles": distance_miles,
            "duration_seconds": duration_sec_int,
            "duration_text": duration_text,
            "estimated_arrival": estimated_arrival,
            "geometry": {
                "type": "LineString",
                "coordinates": coordinates,
            },
            "summary": summary,
        }

    @staticmethod
    def _build_route_summary(raw_route: dict[str, Any], index: int, distance_miles: float) -> str:
        legs = raw_route.get("legs")
        if isinstance(legs, list) and legs:
            first_leg = legs[0]
            if isinstance(first_leg, dict):
                leg_summary = first_leg.get("summary")
                if isinstance(leg_summary, str) and leg_summary.strip():
                    return f"Via {leg_summary.strip()}"
        return f"Route {index} ({distance_miles:.2f} miles via Mapbox driving profile)"


class RouteGenerationService:
    """Orchestrates geocoding and alternative route generation for origin/destination names."""

    def __init__(
        self,
        geocoding_service: GeocodingService | None = None,
        routing_service: MapboxRoutingService | None = None,
    ):
        self.geocoding_service = geocoding_service or GeocodingService()
        self.routing_service = routing_service or MapboxRoutingService()

    def generate(
        self,
        origin_name: str,
        destination_name: str,
        departure_datetime: datetime,
    ) -> dict[str, Any]:
        origin = self.geocoding_service.geocode(origin_name, label="origin")
        destination = self.geocoding_service.geocode(destination_name, label="destination")

        if are_coordinates_equal(
            origin["latitude"],
            origin["longitude"],
            destination["latitude"],
            destination["longitude"],
        ):
            raise SameOriginDestinationError()

        routes = self.routing_service.get_routes(
            origin_coords=(origin["latitude"], origin["longitude"]),
            destination_coords=(destination["latitude"], destination["longitude"]),
            departure_datetime=departure_datetime,
        )

        # Preserve user-facing input names alongside geocoded coordinates.
        return {
            "origin": {
                "name": origin_name.strip(),
                "latitude": origin["latitude"],
                "longitude": origin["longitude"],
            },
            "destination": {
                "name": destination_name.strip(),
                "latitude": destination["latitude"],
                "longitude": destination["longitude"],
            },
            "routes": routes,
        }
