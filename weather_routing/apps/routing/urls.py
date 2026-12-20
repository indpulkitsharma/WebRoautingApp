"""URL configuration for the routing app."""

from django.urls import path

from .views import GenerateRoutesView

app_name = "routing"

urlpatterns = [
    path("generate/", GenerateRoutesView.as_view(), name="generate-routes"),
]
