"""Signals the users app emits (spec 0041 #7).

``mobile_verified`` announces that a user has just proved a mobile number by
OTP — at sign-up or OTP sign-in. ``apps.cases`` listens, to link a signatory
to the number the filer entered for them, without ``apps.users`` importing it.
"""

from django.dispatch import Signal

# kwargs: user, mobile_number
mobile_verified = Signal()
