"""Shared utility views for the weather_routing project."""

import logging

from django.db import DatabaseError, OperationalError, connections
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)


class HealthCheckView(APIView):
    """
    Service health and database readiness endpoint.

    Executes a lightweight `SELECT 1` query against the default PostgreSQL
    connection to verify live connectivity without exposing internal details.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, *args, **kwargs):
        try:
            connection = connections["default"]
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
        except (OperationalError, DatabaseError):
            logger.exception("Database health check failed.")
            return Response(
                {
                    "status": "error",
                    "message": "Weather Routing Backend is running, but database connection failed",
                    "database": "disconnected",
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response(
            {
                "status": "success",
                "message": "Weather Routing Backend is running",
                "database": "connected",
            },
            status=status.HTTP_200_OK,
        )
