"""Django URL configuration."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.utils.html import format_html
from health_check.views import HealthCheckView

from apps.core.views import index


def mark_fixed_otp(site):
    """Put a red warning badge next to the admin header (every admin page, login too)."""
    site.site_header = format_html(
        '{} <span style="background:#ba2121;color:#fff;padding:2px 8px;margin-left:10px;">'
        "⚠ OTP FIXED CODE ENABLED</span>",
        site.site_header,
    )


# Registration and sign-in accept one shared code; make that impossible to miss.
if settings.OTP_FIXED_CODE_ENABLED:
    mark_fixed_otp(admin.site)

urlpatterns = [
    path("", index),
    path("admin/", admin.site.urls),
    # apps.api owns the schema, docs and health routes; each domain app is
    # mounted here so the whole API surface is visible in one file.
    path("api/", include("apps.api.urls")),
    path("api/v1/", include("apps.core.urls")),
    path("api/v1/", include("apps.users.urls")),
    path("api/v1/", include("apps.locations.urls")),
    path("api/v1/", include("apps.organizations.urls")),
    path("api/v1/", include("apps.dristi_requests.urls")),
    path("api/v1/", include("apps.pdf.urls")),
    path("api/v1/", include("apps.cases.urls")),
    path("api/v1/", include("apps.workflows.urls")),
    path("api/v1/", include("apps.scrutiny.urls")),
]

# This is a startup switch: omitting these URLconfs makes their endpoints
# return 404 and removes their operations from the generated OpenAPI schema.
if settings.FF_ALPHA_RELEASE:
    urlpatterns.append(path("api/v1/", include("apps.hearings.urls")))
    urlpatterns.append(path("api/v1/", include("apps.applications.urls")))
    urlpatterns.append(path("api/v1/", include("apps.orders.urls")))
    urlpatterns.append(path("api/v1/", include("apps.processes.urls")))

urlpatterns += [
    path("api/v1/", include("apps.esign.urls")),
    path("api/v1/", include("apps.cms.urls")),
    path("api/v1/", include("apps.payments.urls")),
    path("api/v1/", include("apps.notifications.urls")),
    path(
        "health/",
        HealthCheckView.as_view(
            # Import-string names (3.21+, and the same in 4.x). Bare classes
            # make 3.24 raise TypeError on every request. apps.api.health hides
            # database errors from the response and gives each probe its own
            # time-bounded connection.
            checks=[
                "apps.api.health.Database",
                # cache_key's non-empty default makes 3.x warn on every
                # request although the check ignores it. 4.x drops the
                # field, so remove this override with the 4.x upgrade.
                ("apps.api.health.Cache", {"cache_key": None}),
                # Redis is the Dramatiq broker.
                "apps.api.health.RedisHealthCheck",
            ]
        ),
    ),
]

# local.py installs the toolbar middleware; without its URLs every HTML page
# fails with "'djdt' is not a registered namespace".
if "debug_toolbar" in settings.INSTALLED_APPS:
    urlpatterns += [path("__debug__/", include("debug_toolbar.urls"))]

# Standard error shape for /api/ requests that never reach DRF — spec 0000 section 9.5.
handler400 = "apps.api.errors.handler400"
handler403 = "apps.api.errors.handler403"
handler404 = "apps.api.errors.handler404"
handler500 = "apps.api.errors.handler500"
