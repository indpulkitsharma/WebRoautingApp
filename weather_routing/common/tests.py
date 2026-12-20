"""Tests for shared API endpoints."""

from unittest.mock import MagicMock, patch

from django.db import OperationalError
from django.test import SimpleTestCase
from django.urls import reverse


class HealthCheckViewTests(SimpleTestCase):
    """Verify healthy and database-failure responses for GET /api/health/."""

    def test_health_check_success_when_database_connected(self):
        mock_cursor = MagicMock()
        mock_cursor.__enter__.return_value = mock_cursor
        mock_cursor.fetchone.return_value = (1,)

        mock_connection = MagicMock()
        mock_connection.cursor.return_value = mock_cursor

        with patch("common.views.connections") as mock_connections:
            mock_connections.__getitem__.return_value = mock_connection
            response = self.client.get(reverse("common:health-check"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "status": "success",
                "message": "Weather Routing Backend is running",
                "database": "connected",
            },
        )
        mock_cursor.execute.assert_called_once_with("SELECT 1")

    def test_health_check_returns_503_when_database_unavailable(self):
        mock_connection = MagicMock()
        mock_connection.cursor.side_effect = OperationalError("connection refused")

        with patch("common.views.connections") as mock_connections:
            mock_connections.__getitem__.return_value = mock_connection
            with self.assertLogs("common.views", level="ERROR"):
                response = self.client.get(reverse("common:health-check"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json(),
            {
                "status": "error",
                "message": "Weather Routing Backend is running, but database connection failed",
                "database": "disconnected",
            },
        )
        self.assertNotIn("connection refused", response.content.decode("utf-8"))
