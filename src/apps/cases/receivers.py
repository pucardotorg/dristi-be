"""Signal receivers of the cases module.

``apps.payments`` announces each successful payment (spec 0017 #14); the case
acts only on a demand it raised itself, found by the demand id it stored
(``FilingDemand``), never by the demand's references.
"""

from django.dispatch import receiver

from apps.payments.signals import payment_completed

from .services import fees


@receiver(payment_completed, dispatch_uid="cases_file_on_payment")
def file_on_payment(sender, payment, demand, items, demand_paid, **kwargs):
    """File the case once its filing bill is paid in full (efiling ``LIFE``, §4)."""
    fees.on_payment_completed(demand.pk, demand_paid)
