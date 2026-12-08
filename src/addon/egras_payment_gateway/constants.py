"""e-GRAS wire constants, status vocabulary and internal failure codes.

Everything here is e-GRAS specific. The failure codes are *internal* (spec 0022
#10): they ride on ``ProviderError.code`` / ``ProviderStatus.failure_code`` and
are stored on ``Payment.failure_code``, but ``apps.payments`` maps the exception
*class* to its own registered API code. No e-GRAS code ever reaches a client.
"""

import re
from zoneinfo import ZoneInfo

PROVIDER_NAME = "egras"
PROVIDER_PATH = "addon.egras_payment_gateway.provider.EGRASPaymentProvider"

# e-GRAS carries whole rupees on IST timestamps with no timezone suffix.
IST = ZoneInfo("Asia/Kolkata")

# ---------------------------------------------------------------------------
# Initiation form fields (spec 0022 #4.2)
# ---------------------------------------------------------------------------
FIELD_DTO = "DTO"
FIELD_STO = "STO"
FIELD_DDO = "DDO"
FIELD_DEPT_CODE = "Deptcode"
FIELD_OFFICE_NAME = "Officename"
FIELD_USER_ID = "USERID"
FIELD_CHALLAN_YEAR = "ChallanYear"
FIELD_APPLICATION_NUMBER = "Applicationnumber"
FIELD_FULLNAME = "Fullname"
FIELD_CITYNAME = "Cityname"
FIELD_ADDRESS = "Address"
FIELD_PINCODE = "PINCODE"
FIELD_SECURITY_EMAIL = "Securityemail"
FIELD_SECURITY_PHONE = "Securityphone"
FIELD_BANK = "bank"
FIELD_PTYPE = "ptype"
FIELD_REMARKS = "Remarks"
FIELD_TOTAL_AMOUNT = "TotalAmount"
FIELD_SCHEME_COUNT = "SCHEMECOUNT"
FIELD_UURL = "UURL"
# The NIC field list marks VALID_UPTO "manual payment only", but e-GRAS staging
# rejects a net-banking (ptype=N) request without it ("missing valid_upto date")
# and bounces the browser straight back to UURL. Sent as dd/mm/yyyy.
FIELD_VALID_UPTO = "VALID_UPTO"
VALID_UPTO_FORMAT = "%d/%m/%Y"

# Only net banking / UPI is in scope (spec 0022 #4.1); manual challans (``M``)
# are out of scope.
PTYPE_NET_BANKING = "N"

# Scheme field naming, from the NIC v3.6 sample request (page 12): the first
# head posts as ``SCHEMENAME`` (no suffix) with ``FEEAMOUNT1``. The field-list
# notes say ``SCHEMENAME1``; the working sample is authoritative, so the first
# scheme name carries no suffix. The multi-scheme suffix pattern
# (``SCHEMENAME2…`` vs ``SCHEMENAME1…``) has no sample and must be confirmed
# with NIC — so EGRAS_MAX_SCHEMES defaults to 1 (SCHEMECOUNT=1) until it is.
SCHEME_NAME_FIELD = "SCHEMENAME"
FEE_AMOUNT_FIELD = "FEEAMOUNT"
FIRST_SCHEME_INDEX = 1


def scheme_name_field(index: int) -> str:
    """Form field name for the ``index``-th scheme (1-based).

    The first head is ``SCHEMENAME`` (no suffix), per the NIC sample; later
    heads are ``SCHEMENAME2``, ``SCHEMENAME3``, …
    """

    if index == FIRST_SCHEME_INDEX:
        return SCHEME_NAME_FIELD
    return f"{SCHEME_NAME_FIELD}{index}"


def fee_amount_field(index: int) -> str:
    """Form field name for the ``index``-th fee amount (1-based): ``FEEAMOUNT1`` …"""

    return f"{FEE_AMOUNT_FIELD}{index}"


# Slot layout (NIC v3.7, "Important Notes" under the form field table):
# SCHEMENAME1-4 carry government charges (heads of account); SCHEMENAME5-9
# carry service charges, each an ``IFSC-AccountNumber`` credited directly, with
# its amount one slot further on: SCHEMENAME5 -> FEEAMOUNT6 … SCHEMENAME9 ->
# FEEAMOUNT10. SCHEMECOUNT is at most 9.
MAX_GOVERNMENT_SCHEMES = 4
MAX_SERVICE_ACCOUNTS = 5


def service_scheme_name_field(index: int) -> str:
    """Form field name for the ``index``-th service account (1-based): ``SCHEMENAME5`` …"""

    return f"{SCHEME_NAME_FIELD}{MAX_GOVERNMENT_SCHEMES + index}"


def service_fee_amount_field(index: int) -> str:
    """Form field name for the ``index``-th service amount (1-based): ``FEEAMOUNT6`` …"""

    return f"{FEE_AMOUNT_FIELD}{MAX_GOVERNMENT_SCHEMES + 1 + index}"


# A head of account is a 17-character government scheme code, ``NNNN-NN-NNN-NN-NN``.
SCHEME_CODE_RE = re.compile(r"^\d{4}-\d{2}-\d{3}-\d{2}-\d{2}$")

# A service-charge account is ``IFSC-AccountNumber``: an 11-character IFSC
# (4 letters, ``0``, 6 alphanumerics) and a 9-18 digit Indian account number.
SERVICE_ACCOUNT_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}-\d{9,18}$")

# ``Applicationnumber`` is at most 20 characters (spec 0022 #4.2, #4.4).
MAX_APPLICATION_NUMBER = 20

# ---------------------------------------------------------------------------
# Callback / verification field names (spec 0022 #5.1, #6.2)
# ---------------------------------------------------------------------------
CALLBACK_APPLICATION_NUMBER = "applicationnumber"
CALLBACK_GRN = "grn"
CALLBACK_STATUS = "status"
CALLBACK_CIN = "cin"
CALLBACK_BANKCODE = "bankcode"
CALLBACK_AMOUNT = "amount"
CALLBACK_TDATE = "tdate"
CALLBACK_PAYMENT_TYPE = "payment_type"
# e-GRAS v3.7 sends the whole response as one encrypted field instead of the
# plain fields above (spec 0022 #5.4). Present => decrypt it first.
CALLBACK_PAYRES = "payres"

# SOAP GRN status service (spec 0022 #6.1). The operation looks a transaction
# up by *our own* identity — never by a callback-supplied GRN. These values are
# taken from the live WSDL (grn_status.asmx?WSDL): a .NET ASMX service in the
# default ``http://tempuri.org/`` namespace, whose GetGrnDetails_identity takes
# parameters named ``identity`` (our Applicationnumber) and ``dept`` (our
# Deptcode) and returns an ArrayOfGrnDetails.
SOAP_OPERATION = "GetGrnDetails_identity"
SOAP_NAMESPACE = "http://tempuri.org/"
SOAP_ACTION = f"{SOAP_NAMESPACE}{SOAP_OPERATION}"
SOAP_PARAM_APPLICATION = "identity"
SOAP_PARAM_DEPT_CODE = "dept"
SOAP_CONTENT_TYPE = "text/xml; charset=utf-8"

# ``GrnDetails`` elements in the SOAP verification response (inside the
# ArrayOfGrnDetails the identity lookup returns).
GRN_DETAILS_ELEMENT = "GrnDetails"
GRN_ELEMENT = "GRN"
AMOUNT_ELEMENT = "Amount"
PURPOSE_ELEMENT = "Purpose"
STATUS_ELEMENT = "Status"
CIN_ELEMENT = "CIN"
BANKDATE_ELEMENT = "Bankdate"

# ---------------------------------------------------------------------------
# e-GRAS status vocabulary (spec 0022 #6.3), matched case-insensitively.
# ---------------------------------------------------------------------------
# NIC is inconsistent across docs/samples: the v3.6 GrnDetails sample says
# "Successfull", the v3.7 Process doc says "Successful", and the callback table
# says "Success". Accept all three so a real success is never missed (a missed
# success would strand a debited payer at PENDING until the horizon).
STATUS_SUCCESS = {"successful", "successfull", "success"}
STATUS_FAILURE = "failure"
STATUS_PENDING = "pending"
STATUS_NOT_FOUND = "not found"

# ---------------------------------------------------------------------------
# Internal failure codes (spec 0022 #10)
# ---------------------------------------------------------------------------
EGRAS_DISABLED = "EGRAS_DISABLED"
EGRAS_INVALID_CONFIGURATION = "EGRAS_INVALID_CONFIGURATION"
EGRAS_UNSUPPORTED_CURRENCY = "EGRAS_UNSUPPORTED_CURRENCY"
EGRAS_SCHEME_UNMAPPED = "EGRAS_SCHEME_UNMAPPED"
EGRAS_FRACTIONAL_AMOUNT = "EGRAS_FRACTIONAL_AMOUNT"
EGRAS_TOO_MANY_SCHEMES = "EGRAS_TOO_MANY_SCHEMES"
EGRAS_TOO_MANY_SERVICE_ACCOUNTS = "EGRAS_TOO_MANY_SERVICE_ACCOUNTS"
EGRAS_SERVICE_CHARGE_ONLY = "EGRAS_SERVICE_CHARGE_ONLY"
EGRAS_AMOUNT_INCONSISTENT = "EGRAS_AMOUNT_INCONSISTENT"
EGRAS_INVALID_PAYER = "EGRAS_INVALID_PAYER"
EGRAS_INVALID_BANK = "EGRAS_INVALID_BANK"
EGRAS_BANK_REQUIRED = "EGRAS_BANK_REQUIRED"
EGRAS_CALLBACK_MALFORMED = "EGRAS_CALLBACK_MALFORMED"
EGRAS_VERIFY_TIMEOUT = "EGRAS_VERIFY_TIMEOUT"
EGRAS_VERIFY_UNAVAILABLE = "EGRAS_VERIFY_UNAVAILABLE"
EGRAS_VERIFY_MALFORMED = "EGRAS_VERIFY_MALFORMED"
EGRAS_VERIFY_EMPTY = "EGRAS_VERIFY_EMPTY"
EGRAS_PAYMENT_FAILED = "EGRAS_PAYMENT_FAILED"
EGRAS_SUCCESS_INCOMPLETE = "EGRAS_SUCCESS_INCOMPLETE"
EGRAS_UNKNOWN_STATUS = "EGRAS_UNKNOWN_STATUS"
# The encrypted callback (payRes) could not be decrypted: uncorrelatable, so the
# poller resolves the payment instead (spec 0022 #5.4).
EGRAS_RESPONSE_DECRYPT_FAILED = "EGRAS_RESPONSE_DECRYPT_FAILED"
# The decrypted callback's checksum did not match (logged, not enforced: AES-GCM
# already authenticates the payload, and verification is the real gate).
EGRAS_CHECKSUM_MISMATCH = "EGRAS_CHECKSUM_MISMATCH"
# ``ProviderStatus.reconciliation_code`` when one Applicationnumber has more
# than one successful GRN (a double payment): credited once, flagged.
EGRAS_MULTIPLE_SUCCESS = "EGRAS_MULTIPLE_SUCCESS"

# Safe, user-presentable message kept on ``ProviderStatus.failure_message``; the
# raw e-GRAS ``Status`` text only ever goes to the log line (spec 0022 #10).
FAILURE_MESSAGE = "The payment could not be completed at e-GRAS."

# ---------------------------------------------------------------------------
# Structured log events (spec 0022 #12)
# ---------------------------------------------------------------------------
LOGGER_NAME = "addon.egras_payment_gateway"
EVENT_REQUEST_BUILT = "EGRAS_REQUEST_BUILT"
EVENT_CALLBACK_RECEIVED = "EGRAS_CALLBACK_RECEIVED"
EVENT_VERIFY_REQUEST = "EGRAS_VERIFY_REQUEST"
EVENT_VERIFY_RESPONSE = "EGRAS_VERIFY_RESPONSE"
EVENT_MULTIPLE_SUCCESS = EGRAS_MULTIPLE_SUCCESS
