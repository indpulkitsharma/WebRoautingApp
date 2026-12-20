"""Reusable Mapbox Geocoding API client."""

import logging
from typing import Any

import requests
from django.conf import settings

from ..exceptions import (
    LocationNotFoundError,
    MapboxAuthenticationError,
    MapboxConfigurationError,
    MapboxConnectionError,
    MapboxResponseError,
    MapboxTimeoutError,
)
from ..utils import validate_coordinates

logger = logging.getLogger(__name__)


class GeocodingService:
    """Converts human-readable location names into validated geographical coordinates."""

    def __init__(
        self,
        access_token: str | None = None,
        base_url: str | None = None,
        timeout_seconds: int | None = None,
        session: requests.Session | None = None,
    ):
        self.access_token = (
            access_token if access_token is not None else settings.MAPBOX_ACCESS_TOKEN
        ).strip()
        self.base_url = base_url or settings.MAPBOX_GEOCODING_BASE_URL
        self.timeout_seconds = (
            timeout_seconds if timeout_seconds is not None else settings.MAPBOX_REQUEST_TIMEOUT_SECONDS
        )
        self.session = session or requests.Session()

    def _ensure_token_configured(self) -> None:
        if not self.access_token:
            logger.error("MAPBOX_ACCESS_TOKEN is missing.")
            raise MapboxConfigurationError("Mapbox API access token is not configured.")

    def geocode(self, location_name: str, label: str = "location") -> dict[str, Any]:
        """
        Resolve a location name via Mapbox Geocoding API v6 forward endpoint.

        Returns:
            dict with keys: name, latitude, longitude
        """
        query = (location_name or "").strip()
        if not query:
            raise LocationNotFoundError(f"A valid {label} name is required.")

        self._ensure_token_configured()

        # Pass query and token via query parameters so user input is never placed in URL paths.
        params = {
            "q": query,
            "limit": 1,
            "access_token": self.access_token,
        }

        try:
            response = self.session.get(
                self.base_url,
                params=params,
                timeout=self.timeout_seconds,
            )
        except requests.Timeout:
            logger.warning("Mapbox geocoding request timed out for %s.", label)
            raise MapboxTimeoutError("Geocoding request timed out. Please try again.")
        except requests.RequestException as exc:
            # Log only the exception class name so query strings containing tokens never appear in logs.
            logger.error("Mapbox geocoding connection error (%s).", exc.__class__.__name__)
            raise MapboxConnectionError("Unable to reach the geocoding service.")

        self._check_response_status(response)

        try:
            payload = response.json()
        except ValueError:
            logger.error("Mapbox geocoding returned non-JSON payload.")
            raise MapboxResponseError("Geocoding service returned invalid JSON.")

        return self._parse_feature(payload, fallback_name=query, label=label)

    def _check_response_status(self, response: requests.Response) -> None:
        if response.status_code in (401, 403):
            logger.error("Mapbox geocoding authentication failed (HTTP %s).", response.status_code)
            raise MapboxAuthenticationError("Mapbox authentication failed. Verify server credentials.")
        if response.status_code != 200:
            logger.error("Mapbox geocoding returned HTTP %s.", response.status_code)
            raise MapboxResponseError("Geocoding service returned an unexpected error.")

    def _parse_feature(self, payload: Any, fallback_name: str, label: str) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise MapboxResponseError("Geocoding service returned an unexpected format.")

        features = payload.get("features")
        if not isinstance(features, list):
            raise MapboxResponseError("Geocoding response is missing features data.")

        if not features:
            raise LocationNotFoundError(
                f"Could not find geographical coordinates for {label}: '{fallback_name}'."
            )

        feature = features[0]
        if not isinstance(feature, dict):
            raise MapboxResponseError("Geocoding feature entry is malformed.")

        geometry = feature.get("geometry")
        if not isinstance(geometry, dict) or not isinstance(geometry.get("coordinates"), list):
            raise MapboxResponseError("Geocoding response is missing geometry coordinates.")

        coords = geometry["coordinates"]
        if len(coords) < 2:
            raise MapboxResponseError("Geocoding coordinates are incomplete.")

        # GeoJSON coordinate order is [longitude, latitude]
        longitude, latitude = coords[0], coords[1]
        validated_lat, validated_lon = validate_coordinates(latitude, longitude)

        properties = feature.get("properties") if isinstance(feature.get("properties"), dict) else {}
        resolved_name = (
            properties.get("full_address")
            or properties.get("name_preferred")
            or properties.get("name")
            or feature.get("place_name")
            or fallback_name
        )

        return {
            "name": fallback_name if not isinstance(resolved_name, str) else resolved_name,
            "latitude": validated_lat,
            "longitude": validated_lon,
        }
