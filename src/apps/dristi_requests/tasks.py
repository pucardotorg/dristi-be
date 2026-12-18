"""Background jobs for the request workflow (spec 0010 RQ-7).

Schedules are in UTC and run by the ``scheduler`` service (spec 0026 #7.1).
"""

from dramatiq import actor
from dramatiq_crontab import cron

from . import services


@cron("*/15 * * * *")  # every 15 minutes
@actor(max_retries=0)
def route_unrouted_requests() -> int:
    """Open the next step of every request left unrouted, once an approver exists."""
    return services.route_unrouted_requests()
