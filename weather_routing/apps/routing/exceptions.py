"""Domain-specific exceptions for the routing application."""

from rest_framework import status


class RoutingServiceError(Exception):
    """Base exception for routing failures mapped to safe HTTP responses."""

    default_message = "Unable to process routing request."
    default_code = "routing_error"
    http_status = status.HTTP_500_INTERNAL_SERVER_ERROR

    def __init__(self, message: str | None = None, code: str | None = None, http_status: int | None = None):
        self.message = message or self.default_message
        self.code = code or self.default_code
        if http_status is not None:
            self.http_status = http_status
        super().__init__(self.message)


class InvalidCoordinatesError(RoutingServiceError):
    default_message = "Provided geographical coordinates are invalid."
    default_code = "invalid_coordinates"
    http_status = status.HTTP_400_BAD_REQUEST


class SameOriginDestinationError(RoutingServiceError):
    default_message = "Origin and destination cannot be the same location."
    default_code = "same_origin_destination"
    http_status = status.HTTP_400_BAD_REQUEST


class LocationNotFoundError(RoutingServiceError):
    default_message = "The requested location could not be found."
    default_code = "location_not_found"
    http_status = status.HTTP_404_NOT_FOUND


class NoRouteFoundError(RoutingServiceError):
    default_message = "No drivable routes are available between the specified locations."
    default_code = "no_route_found"
    http_status = status.HTTP_404_NOT_FOUND


class MapboxConfigurationError(RoutingServiceError):
    default_message = "Routing service is not properly configured."
    default_code = "mapbox_configuration_error"
    http_status = status.HTTP_503_SERVICE_UNAVAILABLE


class MapboxAuthenticationError(RoutingServiceError):
    default_message = "Routing provider authentication failed."
    default_code = "mapbox_authentication_error"
    http_status = status.HTTP_502_BAD_GATEWAY


class MapboxTimeoutError(RoutingServiceError):
    default_message = "Routing provider request timed out. Please try again."
    default_code = "mapbox_timeout"
    http_status = status.HTTP_504_GATEWAY_TIMEOUT


class MapboxConnectionError(RoutingServiceError):
    default_message = "Unable to connect to the routing provider."
    default_code = "mapbox_connection_error"
    http_status = status.HTTP_502_BAD_GATEWAY


class MapboxResponseError(RoutingServiceError):
    default_message = "Received an unexpected response from the routing provider."
    default_code = "mapbox_response_error"
    http_status = status.HTTP_502_BAD_GATEWAY
