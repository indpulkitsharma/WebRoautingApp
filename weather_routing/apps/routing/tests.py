"""Automated tests for routing utilities, services, and API endpoints."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import requests
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from .exceptions import (
    InvalidCoordinatesError,
    LocationNotFoundError,
    MapboxAuthenticationError,
    MapboxConfigurationError,
    MapboxConnectionError,
    MapboxResponseError,
    MapboxTimeoutError,
    NoRouteFoundError,
    SameOriginDestinationError,
)
from .services import GeocodingService, MapboxRoutingService
from .utils import (
    calculate_estimated_arrival,
    format_duration,
    meters_to_miles,
    validate_coordinates,
)


def _mock_response(status_code: int, json_data=None, raise_json_error: bool = False) -> MagicMock:
    response = MagicMock(spec=requests.Response)
    response.status_code = status_code
    if raise_json_error:
        response.json.side_effect = ValueError("Invalid JSON")
    else:
        response.json.return_value = json_data
    return response


def _geocode_payload(lon: float, lat: float, full_address: str) -> dict:
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {"full_address": full_address},
            }
        ],
    }


def _directions_payload(route_count: int = 3, code: str = "Ok") -> dict:
    routes = []
    for idx in range(1, route_count + 1):
        routes.append(
            {
                "distance": 346813.0 + (idx - 1) * 15000.0,
                "duration": 13500.0 + (idx - 1) * 900.0,
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[-74.006, 40.7128], [-72.5, 41.5], [-71.0589, 42.3601]],
                },
                "legs": [{"summary": f"I-95 Route {idx}"}],
            }
        )
    return {"code": code, "routes": routes}


class RoutingUtilsTests(SimpleTestCase):
    """Test distance conversion, duration formatting, ETA, and coordinate validation."""

    def test_meters_to_miles(self):
        self.assertEqual(meters_to_miles(0), 0.0)
        self.assertEqual(meters_to_miles(1609.344), 1.0)
        self.assertEqual(meters_to_miles(346813.0), 215.5)

    def test_meters_to_miles_rejects_invalid_values(self):
        with self.assertRaises(ValueError):
            meters_to_miles(-10)
        with self.assertRaises(ValueError):
            meters_to_miles(float("nan"))

    def test_format_duration(self):
        self.assertEqual(format_duration(0), "0 minutes")
        self.assertEqual(format_duration(20), "less than 1 minute")
        self.assertEqual(format_duration(60), "1 minute")
        self.assertEqual(format_duration(2700), "45 minutes")
        self.assertEqual(format_duration(3600), "1 hour")
        self.assertEqual(format_duration(3660), "1 hour 1 minute")
        self.assertEqual(format_duration(13500), "3 hours 45 minutes")

    def test_calculate_estimated_arrival_preserves_timezone(self):
        est = timezone(timedelta(hours=-5))
        departure = datetime(2026, 12, 21, 9, 0, 0, tzinfo=est)
        self.assertEqual(
            calculate_estimated_arrival(departure, 13500),
            "2026-12-21T12:45:00-05:00",
        )

    def test_validate_coordinates(self):
        self.assertEqual(validate_coordinates(40.7128, -74.006), (40.7128, -74.006))
        with self.assertRaises(InvalidCoordinatesError):
            validate_coordinates(95.0, -74.006)
        with self.assertRaises(InvalidCoordinatesError):
            validate_coordinates(40.7128, 190.0)
        with self.assertRaises(InvalidCoordinatesError):
            validate_coordinates(float("inf"), -74.006)
        with self.assertRaises(InvalidCoordinatesError):
            validate_coordinates("40.7128", -74.006)  # type: ignore[arg-type]


@override_settings(MAPBOX_ACCESS_TOKEN="test-mapbox-token")
class GeocodingServiceTests(SimpleTestCase):
    """Test Mapbox Geocoding API client error handling and parsing."""

    def test_geocode_success(self):
        mock_session = MagicMock()
        mock_session.get.return_value = _mock_response(
            200, _geocode_payload(-74.006, 40.7128, "New York, New York, United States")
        )
        service = GeocodingService(session=mock_session)
        result = service.geocode("New York, USA", label="origin")
        self.assertEqual(result["latitude"], 40.7128)
        self.assertEqual(result["longitude"], -74.006)
        self.assertIn("New York", result["name"])

    def test_geocode_location_not_found(self):
        mock_session = MagicMock()
        mock_session.get.return_value = _mock_response(200, {"type": "FeatureCollection", "features": []})
        service = GeocodingService(session=mock_session)
        with self.assertRaises(LocationNotFoundError):
            service.geocode("NonexistentPlaceXYZ", label="origin")

    def test_geocode_auth_failure(self):
        mock_session = MagicMock()
        mock_session.get.return_value = _mock_response(401, {"message": "Not Authorized"})
        service = GeocodingService(session=mock_session)
        with self.assertLogs("apps.routing.services.geocoding_service", level="ERROR"):
            with self.assertRaises(MapboxAuthenticationError):
                service.geocode("Boston, USA", label="destination")

    def test_geocode_timeout(self):
        mock_session = MagicMock()
        mock_session.get.side_effect = requests.Timeout("timed out")
        service = GeocodingService(session=mock_session)
        with self.assertLogs("apps.routing.services.geocoding_service", level="WARNING"):
            with self.assertRaises(MapboxTimeoutError):
                service.geocode("Boston, USA", label="destination")

    def test_geocode_connection_error(self):
        mock_session = MagicMock()
        mock_session.get.side_effect = requests.ConnectionError("dns failure")
        service = GeocodingService(session=mock_session)
        with self.assertLogs("apps.routing.services.geocoding_service", level="ERROR"):
            with self.assertRaises(MapboxConnectionError):
                service.geocode("Boston, USA", label="destination")

    @override_settings(MAPBOX_ACCESS_TOKEN="")
    def test_geocode_missing_token(self):
        service = GeocodingService(session=MagicMock())
        with self.assertLogs("apps.routing.services.geocoding_service", level="ERROR"):
            with self.assertRaises(MapboxConfigurationError):
                service.geocode("Boston, USA", label="destination")


@override_settings(MAPBOX_ACCESS_TOKEN="test-mapbox-token")
class MapboxRoutingServiceTests(SimpleTestCase):
    """Test Mapbox Directions API client parsing and validation."""

    def setUp(self):
        self.departure = datetime(2026, 12, 21, 9, 0, 0, tzinfo=timezone(timedelta(hours=-5)))

    def test_invalid_coordinates_rejected(self):
        service = MapboxRoutingService(session=MagicMock())
        with self.assertRaises(InvalidCoordinatesError):
            service.get_routes((91.0, -74.0), (42.3601, -71.0589), self.departure)

    def test_same_coordinates_rejected(self):
        service = MapboxRoutingService(session=MagicMock())
        with self.assertRaises(SameOriginDestinationError):
            service.get_routes((40.7128, -74.006), (40.7128, -74.006), self.departure)

    def test_no_route_found(self):
        mock_session = MagicMock()
        mock_session.get.return_value = _mock_response(200, {"code": "NoRoute", "routes": []})
        service = MapboxRoutingService(session=mock_session)
        with self.assertRaises(NoRouteFoundError):
            service.get_routes((40.7128, -74.006), (42.3601, -71.0589), self.departure)

    def test_does_not_fabricate_alternatives_when_fewer_returned(self):
        mock_session = MagicMock()
        mock_session.get.return_value = _mock_response(200, _directions_payload(route_count=1))
        service = MapboxRoutingService(session=mock_session)
        routes = service.get_routes((40.7128, -74.006), (42.3601, -71.0589), self.departure)
        self.assertEqual(len(routes), 1)
        self.assertEqual(routes[0]["route_id"], "route_1")

    def test_malformed_response_raises_error(self):
        mock_session = MagicMock()
        mock_session.get.return_value = _mock_response(200, raise_json_error=True)
        service = MapboxRoutingService(session=mock_session)
        with self.assertLogs("apps.routing.services.mapbox_service", level="ERROR"):
            with self.assertRaises(MapboxResponseError):
                service.get_routes((40.7128, -74.006), (42.3601, -71.0589), self.departure)


@override_settings(MAPBOX_ACCESS_TOKEN="secret-token-never-leak")
class GenerateRoutesAPITests(SimpleTestCase):
    """Integration tests for POST /api/routing/generate/ with mocked Mapbox calls."""

    def setUp(self):
        self.url = reverse("routing:generate-routes")
        self.valid_payload = {
            "origin": "New York, USA",
            "destination": "Boston, USA",
            "departure_datetime": "2026-12-21T09:00:00-05:00",
        }

    def test_valid_routing_request_returns_three_routes(self):
        with patch("apps.routing.services.geocoding_service.requests.Session.get") as mock_geo, patch(
            "apps.routing.services.mapbox_service.requests.Session.get"
        ) as mock_dir:
            mock_geo.side_effect = [
                _mock_response(200, _geocode_payload(-74.006, 40.7128, "New York, USA")),
                _mock_response(200, _geocode_payload(-71.0589, 42.3601, "Boston, USA")),
            ]
            mock_dir.return_value = _mock_response(200, _directions_payload(route_count=3))

            response = self.client.post(self.url, data=self.valid_payload, content_type="application/json")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["message"], "Routes generated successfully")
        self.assertEqual(body["data"]["origin"]["name"], "New York, USA")
        self.assertEqual(body["data"]["origin"]["latitude"], 40.7128)
        self.assertEqual(body["data"]["origin"]["longitude"], -74.006)
        self.assertEqual(body["data"]["destination"]["name"], "Boston, USA")

        routes = body["data"]["routes"]
        self.assertEqual(len(routes), 3)
        first = routes[0]
        self.assertEqual(first["route_id"], "route_1")
        self.assertEqual(first["distance_miles"], 215.5)
        self.assertEqual(first["duration_seconds"], 13500)
        self.assertEqual(first["duration_text"], "3 hours 45 minutes")
        self.assertEqual(first["estimated_arrival"], "2026-12-21T12:45:00-05:00")
        self.assertEqual(first["geometry"]["type"], "LineString")
        self.assertEqual(len(first["geometry"]["coordinates"]), 3)
        self.assertEqual(first["summary"], "Via I-95 Route 1")

    def test_missing_origin_returns_400(self):
        payload = {
            "destination": "Boston, USA",
            "departure_datetime": "2026-12-21T09:00:00-05:00",
        }
        response = self.client.post(self.url, data=payload, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["status"], "error")
        self.assertIn("origin", response.json()["errors"])

    def test_missing_destination_returns_400(self):
        payload = {
            "origin": "New York, USA",
            "departure_datetime": "2026-12-21T09:00:00-05:00",
        }
        response = self.client.post(self.url, data=payload, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["status"], "error")
        self.assertIn("destination", response.json()["errors"])

    def test_invalid_datetime_returns_400(self):
        payload = {
            "origin": "New York, USA",
            "destination": "Boston, USA",
            "departure_datetime": "not-a-valid-date",
        }
        response = self.client.post(self.url, data=payload, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["status"], "error")
        self.assertIn("departure_datetime", response.json()["errors"])

    def test_same_origin_and_destination_text_returns_400(self):
        payload = {
            "origin": "New York, USA",
            "destination": "new york, usa",
            "departure_datetime": "2026-12-21T09:00:00-05:00",
        }
        response = self.client.post(self.url, data=payload, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["status"], "error")

    def test_same_resolved_coordinates_returns_400(self):
        payload = {
            "origin": "NYC",
            "destination": "New York City",
            "departure_datetime": "2026-12-21T09:00:00-05:00",
        }
        with patch("apps.routing.services.geocoding_service.requests.Session.get") as mock_geo:
            mock_geo.side_effect = [
                _mock_response(200, _geocode_payload(-74.006, 40.7128, "New York, NY")),
                _mock_response(200, _geocode_payload(-74.006, 40.7128, "New York, NY")),
            ]
            response = self.client.post(self.url, data=payload, content_type="application/json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "same_origin_destination")

    def test_mapbox_auth_failure_does_not_leak_token(self):
        with patch("apps.routing.services.geocoding_service.requests.Session.get") as mock_geo:
            mock_geo.return_value = _mock_response(401, {"message": "Not Authorized"})
            with self.assertLogs("apps.routing.services.geocoding_service", level="ERROR"):
                response = self.client.post(
                    self.url, data=self.valid_payload, content_type="application/json"
                )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["code"], "mapbox_authentication_error")
        self.assertNotIn("secret-token-never-leak", response.content.decode("utf-8"))

    def test_mapbox_timeout_returns_504(self):
        with patch("apps.routing.services.geocoding_service.requests.Session.get") as mock_geo, patch(
            "apps.routing.services.mapbox_service.requests.Session.get"
        ) as mock_dir:
            mock_geo.side_effect = [
                _mock_response(200, _geocode_payload(-74.006, 40.7128, "New York, USA")),
                _mock_response(200, _geocode_payload(-71.0589, 42.3601, "Boston, USA")),
            ]
            mock_dir.side_effect = requests.Timeout("timed out")
            with self.assertLogs("apps.routing.services.mapbox_service", level="WARNING"):
                response = self.client.post(
                    self.url, data=self.valid_payload, content_type="application/json"
                )

        self.assertEqual(response.status_code, 504)
        self.assertEqual(response.json()["code"], "mapbox_timeout")

    def test_no_available_routes_returns_404(self):
        with patch("apps.routing.services.geocoding_service.requests.Session.get") as mock_geo, patch(
            "apps.routing.services.mapbox_service.requests.Session.get"
        ) as mock_dir:
            mock_geo.side_effect = [
                _mock_response(200, _geocode_payload(-74.006, 40.7128, "New York, USA")),
                _mock_response(200, _geocode_payload(-71.0589, 42.3601, "Boston, USA")),
            ]
            mock_dir.return_value = _mock_response(200, {"code": "Ok", "routes": []})
            response = self.client.post(
                self.url, data=self.valid_payload, content_type="application/json"
            )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "no_route_found")
