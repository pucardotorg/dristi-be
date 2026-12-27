"""API URL routing."""

from django.conf import settings
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from apps.core.views import ApiVersionChangeLogViewSet, LanguageViewSet, health_check

router = DefaultRouter()
router.register(
    r"api-version-changelogs",
    ApiVersionChangeLogViewSet,
    basename="api-version-changelog",
)
router.register(r"languages", LanguageViewSet, basename="language")

urlpatterns = [
    path("v1/", include(router.urls)),
    path("v1/health/", health_check, name="health"),
]

# Startup switch: when off, the schema and Swagger UI routes are not registered
# and return 404.
if settings.API_DOCS_ENABLED:
    urlpatterns += [
        path("schema/", SpectacularAPIView.as_view(), name="api-schema"),
        path("docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
    ]
