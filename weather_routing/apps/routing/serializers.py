"""Serializers for routing request validation and response serialization."""

from rest_framework import serializers


class RouteGenerationRequestSerializer(serializers.Serializer):
    """Validates POST /api/routing/generate/ payloads."""

    origin = serializers.CharField(
        max_length=255,
        trim_whitespace=True,
        error_messages={
            "required": "Origin is required.",
            "blank": "Origin cannot be blank.",
            "null": "Origin cannot be null.",
        },
    )
    destination = serializers.CharField(
        max_length=255,
        trim_whitespace=True,
        error_messages={
            "required": "Destination is required.",
            "blank": "Destination cannot be blank.",
            "null": "Destination cannot be null.",
        },
    )
    departure_datetime = serializers.DateTimeField(
        error_messages={
            "required": "Departure date and time is required.",
            "null": "Departure date and time cannot be null.",
            "invalid": "Invalid departure_datetime format. Use ISO 8601 (e.g. 2026-12-21T09:00:00-05:00).",
        },
    )

    def validate(self, attrs):
        origin = attrs["origin"]
        destination = attrs["destination"]
        if origin.casefold() == destination.casefold():
            raise serializers.ValidationError(
                {"non_field_errors": ["Origin and destination cannot be the same location."]}
            )
        return attrs


class LocationPointSerializer(serializers.Serializer):
    """Serialized origin or destination coordinate entry."""

    name = serializers.CharField()
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()


class GeoJSONLineStringSerializer(serializers.Serializer):
    """GeoJSON LineString route geometry."""

    type = serializers.CharField()
    coordinates = serializers.ListField(
        child=serializers.ListField(child=serializers.FloatField())
    )


class RouteOptionSerializer(serializers.Serializer):
    """Serialized alternative route option."""

    route_id = serializers.CharField()
    distance_miles = serializers.FloatField()
    duration_seconds = serializers.IntegerField()
    duration_text = serializers.CharField()
    estimated_arrival = serializers.CharField()
    geometry = GeoJSONLineStringSerializer()
    summary = serializers.CharField()


class RouteGenerationDataSerializer(serializers.Serializer):
    """Serialized payload for the `data` field of the routing response."""

    origin = LocationPointSerializer()
    destination = LocationPointSerializer()
    routes = RouteOptionSerializer(many=True)
