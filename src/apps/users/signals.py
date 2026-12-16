"""Signals the users app emits (spec 0041 #7).

``mobile_verified`` announces that a user has just proved a mobile number by
OTP — at sign-up or OTP sign-in. ``apps.cases`` listens, to link a signatory
to the number the filer entered for them, without ``apps.users`` importing it.
"""

import logging

from django.db import transaction
from django.dispatch import Signal

logger = logging.getLogger(__name__)

# kwargs: user, mobile_number
mobile_verified = Signal()


def announce_mobile_verified(sender, user, mobile_number):
    """Send ``mobile_verified`` once the current transaction commits.

    Sent robustly: the user has already signed in or registered when this
    runs, so a listener that fails (a database error while linking) is logged
    and never turns that success into an error response.
    """

    def send():
        for receiver, result in mobile_verified.send_robust(
            sender=sender, user=user, mobile_number=mobile_number
        ):
            if isinstance(result, Exception):
                logger.error(
                    "event=MOBILE_VERIFIED_RECEIVER_FAILED receiver=%s user=%s",
                    getattr(receiver, "__qualname__", receiver),
                    user.pk,
                    exc_info=(type(result), result, result.__traceback__),
                )

    transaction.on_commit(send)
