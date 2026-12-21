"""SBIePay payment gateway integration (spec 0043).

Everything about the SBIePay wire protocol lives here: the AES-encrypted
``EncryptTrans`` redirect packet, the untrusted browser/push responses, the
Double Verification (DV) status lookup and the SBIePay status vocabulary.
``apps.payments`` reaches it only through the ``PAYMENT_PROVIDERS`` setting, so
deleting this package plus its settings entries leaves the payments module
working on the remaining providers.
"""
