"""API views for the routing application."""

import logging

from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .exceptions import RoutingServiceError
from .serializers import (
    RouteGenerationDataSerializer,
    RouteGenerationRequestSerializer,
)
from .services import RouteGenerationService

logger = logging.getLogger(__name__)


class GenerateRoutesView(APIView):
    """
    POST /api/routing/generate/

    Geocodes origin and destination names via Mapbox Geocoding API and
    returns up to three real alternative driving routes with distances,
    durations, ETAs, and GeoJSON geometries.
    """

    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        serializer = RouteGenerationRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {
                    "status": "error",
                    "message": "Invalid routing request.",
                    "errors": serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        validated = serializer.validated_data
        service = RouteGenerationService()

        try:
            result = service.generate(
                origin_name=validated["origin"],
                destination_name=validated["destination"],
                departure_datetime=validated["departure_datetime"],
            )
        except RoutingServiceError as exc:
            return Response(
                {
                    "status": "error",
                    "message": exc.message,
                    "code": exc.code,
                },
                status=exc.http_status,
            )
        except Exception:
            logger.exception("Unexpected error while generating routes.")
            return Response(
                {
                    "status": "error",
                    "message": "An unexpected error occurred while generating routes.",
                    "code": "internal_server_error",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        response_data = RouteGenerationDataSerializer(result).data
        return Response(
            {
                "status": "success",
                "message": "Routes generated successfully",
                "data": response_data,
            },
            status=status.HTTP_200_OK,
        )
