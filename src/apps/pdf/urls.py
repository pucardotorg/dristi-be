"""PDF URL routing, mounted under ``/api/v1/``.

``SimpleRouter`` registers no API root and no ``.json`` format-suffix routes
(spec 0016 "Access", PD-6); ``apps.api`` owns the ``api/v1/`` root.
"""

from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register(r"pdf/jobs", views.PDFJobViewSet, basename="pdf-job")

urlpatterns = [
    path("pdf/render/", views.PDFRenderView.as_view(), name="pdf-render"),
    *router.urls,
]
