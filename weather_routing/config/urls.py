"""Root URL configuration for the weather_routing project."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("common.urls")),
    path("api/routing/", include("apps.routing.urls")),
    path("api/weather/", include("apps.weather.urls")),
    path("api/risk-engine/", include("apps.risk_engine.urls")),
    path("api/recommendations/", include("apps.recommendations.urls")),
]
