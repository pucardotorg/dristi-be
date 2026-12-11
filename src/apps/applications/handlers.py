"""The ``APPLICATION_ACTION`` order item handler (spec 0033 #8.1, catalogue #27).

Registered with ``apps.orders.handlers`` from ``AppConfig.ready()``; it replaces the
orders module's placeholder for the item. ``apps.orders`` never imports this module.
"""

from apps.orders.handlers import OrderItemHandler, Problem, RunResult, get, register

from .enums import OPEN_STATUSES
from .models import Application
from .services import actions

ITEM_CODE = "APPLICATION_ACTION"
TARGET_TYPE = "APPLICATION"
NO_PENDING_APPLICATION = "NO_PENDING_APPLICATION"
MESSAGES = {
    actions.APPLICATION_NOT_OPEN: "The application is not open.",
    NO_PENDING_APPLICATION: "The case has no application pending.",
}


def _problems(found):
    return [Problem(problem.field, problem.code, problem.message) for problem in found]


class ApplicationActionHandler(OrderItemHandler):
    """Hooks the order module calls for catalogue item #27 *Application action*."""

    item_codes = (ITEM_CODE,)

    def _application(self, ctx):
        if getattr(ctx, "target_type", "") != TARGET_TYPE or not getattr(ctx, "target_id", None):
            return None
        return (
            Application.objects.select_related("application_type", "case")
            .filter(pk=ctx.target_id, case_id=ctx.case_id)
            .first()
        )

    def unavailable_reason(self, ctx):
        """Offered only while the case has an application pending (catalogue #27, ``APL-01``)."""
        if not getattr(ctx, "target_id", None):
            pending = Application.objects.filter(case_id=ctx.case_id, status__in=OPEN_STATUSES)
            if not pending.exists():
                return NO_PENDING_APPLICATION, MESSAGES[NO_PENDING_APPLICATION]
            return None
        application = self._application(ctx)
        if application is None:
            return None
        code = actions.unavailable_reason(application)
        return (code, MESSAGES[code]) if code else None

    def validate_target(self, ctx):
        """The target is a submitted application of the order's case (``ITM-04``)."""
        application = self._application(ctx)
        if application is None or application.is_objection:
            return [Problem("target_id", actions.INVALID, "Choose an application of this case.")]
        if actions.unavailable_reason(application):
            return [
                Problem(
                    "target_id",
                    actions.APPLICATION_NOT_OPEN,
                    MESSAGES[actions.APPLICATION_NOT_OPEN],
                )
            ]
        return []

    def defaults(self, ctx):
        application = self._application(ctx)
        return actions.defaults(application) if application is not None else {}

    def asked(self, ctx, values):
        application = self._application(ctx)
        if application is None:
            return None
        which = actions.asked(application, values, ctx.order_date)
        return {key for key, is_asked in which.items() if is_asked} | {"decides"}

    def validate(self, ctx, values, *, complete):
        application = self._application(ctx)
        if application is None:
            return self.validate_target(ctx)
        return _problems(
            actions.validate(
                application,
                values,
                complete=complete,
                business_date=ctx.order_date,
                moves_hearing=_moves_hearing(ctx, application),
            )
        )

    def summary(self, ctx, values):
        application = self._application(ctx)
        if application is None:
            return ""
        return actions.summary(application, values, business_date=ctx.order_date)

    def execute(self, ctx, values, *, run_id):
        """Apply the triggered order (#8.4); idempotent on the order and on ``run_id``."""
        application = self._application(ctx)
        result = actions.apply(
            ctx.target_id,
            values,
            order_id=ctx.order_id,
            order_date=ctx.order_date,
            moves_hearing=application is not None and _moves_hearing(ctx, application),
        )
        return RunResult(result.status, result.payload, result.error_code)


def _moves_hearing(ctx, application):
    """Whether the order moves the application's hearing (#8.2 ``HEARING_MOVE_REQUIRED``)."""
    return bool(application.hearing_id) and ctx.moves_hearing_id == application.hearing_id


def register_with_orders():
    """Register the handler with the orders registry, replacing its placeholder (idempotent)."""
    if not isinstance(get(ITEM_CODE), ApplicationActionHandler):
        register(ApplicationActionHandler())
