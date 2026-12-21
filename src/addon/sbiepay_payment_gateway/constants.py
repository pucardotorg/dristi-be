"""SBIePay wire constants, status vocabulary and internal failure codes.

Everything here is SBIePay specific. The failure codes are *internal* (spec 0043
#14): they ride on ``ProviderError.code`` / ``ProviderStatus.failure_code`` and
are stored on ``Payment.failure_code``, but ``apps.payments`` maps the exception
*class* to its own registered API code. No SBIePay code ever reaches a client.
"""

from zoneinfo import ZoneInfo

PROVIDER_NAME = "sbiepay"
PROVIDER_PATH = "addon.sbiepay_payment_gateway.provider.SBIePayPaymentProvider"

# SBIePay carries IST timestamps with no timezone suffix (Guide §"Push Response").
IST = ZoneInfo("Asia/Kolkata")

SUPPORTED_CURRENCY = "INR"

# ---------------------------------------------------------------------------
# Initiation form fields and the Transaction packet (spec 0043 #4.2, #4.3)
# ---------------------------------------------------------------------------
# Parameter names are case-sensitive (Guide "Handling Case Sensitivity").
FIELD_ENCRYPT_TRANS = "EncryptTrans"
FIELD_MERCHANT_ID = "merchIdVal"
FIELD_MULTI_ACCOUNT = "MultiAccountInstructionDtls"

# Fixed Transaction-packet values (spec 0043 #4.3).
OPERATING_MODE = "DOM"
MERCHANT_COUNTRY = "IN"
AGGREGATOR_ID = "SBIEPAY"
MERCHANT_CUSTOMER_ID = "NA"  # the guide reserves this field for future use
ACCESS_MEDIUM = "ONLINE"
TRANSACTION_SOURCE = "ONLINE"
DEFAULT_PAYMODE = "NB"  # the guide's aggregator-hosted default

# ``Posting Amount`` and account amounts carry two decimals (spec 0043 #4.7).
AMOUNT_DECIMAL_PLACES = 2

# Merchant Order Number: SBIEPAY_ORDER_PREFIX + 32 hex characters (spec 0043 #4.4).
ORDER_NUMBER_BODY_LENGTH = 32
MAX_ORDER_NUMBER = 100

# Other Details caret-field limits (spec 0043 #4.4, Guide Table 4 field 6).
OTHER_DETAILS_MAX_FIELDS = 30
OTHER_DETAILS_MAX_LEN = 1000
OTHER_DETAILS_TAG = "DRISTI"

# Multiaccount currency component of each ``amount|INR|account`` triple (#4.5).
ACCOUNT_CURRENCY = "INR"
MAX_ACCOUNT_IDENTIFIER = 100

# ---------------------------------------------------------------------------
# Browser / push response layout (spec 0043 #5.1), pipe-separated by position.
# ---------------------------------------------------------------------------
# MerchantOrderNumber|ATRN|TransactionStatus|Amount|Currency|PayMode|OtherDetails|
# Reason|BankCode|BankReferenceNumber|TransactionDate|Country|CIN|MerchantID|
# TotalFee^GST|Ref1|...
RESPONSE_ORDER_NUMBER = 0
RESPONSE_ATRN = 1
RESPONSE_STATUS = 2
RESPONSE_AMOUNT = 3
RESPONSE_CURRENCY = 4
RESPONSE_PAY_MODE = 5
RESPONSE_OTHER_DETAILS = 6
RESPONSE_REASON = 7
RESPONSE_BANK_CODE = 8
RESPONSE_BANK_REFERENCE = 9
RESPONSE_TRANSACTION_DATE = 10
RESPONSE_COUNTRY = 11
RESPONSE_CIN = 12
RESPONSE_MERCHANT_ID = 13
RESPONSE_FEE_GST = 14
RESPONSE_MIN_FIELDS = 15  # at least through Total Fee^GST

# Callback form field names (spec 0043 #5.1). Case-sensitive, as the guide sends.
CALLBACK_ENC_DATA = "encData"  # browser channel
CALLBACK_PUSH_DATA = "pushRespData"  # server push channel
CALLBACK_MERCHANT_ID = "merchIdVal"
CALLBACK_BANK_CODE = "Bank_Code"
CHANNEL_BROWSER = "browser"
CHANNEL_PUSH = "push"

# ---------------------------------------------------------------------------
# Double Verification response layout (spec 0043 #6.2), pipe-separated.
# ---------------------------------------------------------------------------
# MerchantID|ATRN|TransactionStatus|Country|Currency|OtherDetails|MerchantOrderNumber|
# Amount|StatusDescription|BankCode|BankReferenceNumber|TransactionDate|PayMode|CIN|
# MerchantID|TotalFee^GST|Ref1|...
DV_MERCHANT_ID = 0
DV_ATRN = 1
DV_STATUS = 2
DV_COUNTRY = 3
DV_CURRENCY = 4
DV_OTHER_DETAILS = 5
DV_ORDER_NUMBER = 6
DV_AMOUNT = 7
DV_STATUS_DESCRIPTION = 8
DV_BANK_CODE = 9
DV_BANK_REFERENCE = 10
DV_TRANSACTION_DATE = 11
DV_PAY_MODE = 12
DV_CIN = 13
DV_FEE_GST = 15  # second MerchantID sits at index 14
DV_MIN_FIELDS = 9  # at least through StatusDescription

# The DV request body (spec 0043 #6.1). ATRN and amount are left blank so a
# forged callback cannot point DV at a different transaction.
DV_QUERY_REQUEST = "queryRequest"
DV_AGGREGATOR_ID = "aggregatorId"
DV_MERCHANT_ID_PARAM = "merchantId"

# DV response timestamp, e.g. "2026-10-15 19:44:00" read as IST.
DV_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# ``Total Fee^GST`` splits a caret-joined pair, e.g. "4.50^0.81".
FEE_GST_SEPARATOR = "^"

# ---------------------------------------------------------------------------
# SBIePay status vocabulary (spec 0043 #6.3), matched case-insensitively.
# ---------------------------------------------------------------------------
# Keyed on ``TransactionStatus``; the parenthesised success descriptions are
# ``StatusDescription`` values, also accepted as a status for robustness.
STATUS_SUCCESS = frozenset(
    {
        "success",
        "payment success",
        "payment in clearing",
        "payment sighted",
        "transaction settled",
        "transaction paid out",
    }
)
STATUS_FAIL = frozenset({"fail", "failed", "failure"})
STATUS_EXPIRED = frozenset({"expired"})
STATUS_ABORT = frozenset({"abort", "aborted"})
STATUS_NO_RECORDS = frozenset({"no records found", "no record found"})
STATUS_PENDING = frozenset({"pending", "booked", "inprogress", "in progress"})
STATUS_REVERSED = frozenset({"cancelled", "canceled", "refund", "refunded"})

# DV request-error bodies (Guide Annexure B). These are a configuration or
# allow-list problem, never a transaction outcome (spec 0043 #6.1).
VERIFY_ERROR_MESSAGES = (
    "invalid merchant id",
    "no valid merchant packet",
    "invalid atrn",
    "invalid request",
    "wrong source url",
    "invalid aggregator",
    "merchant not found",
    "invalid merchant",
)

# ---------------------------------------------------------------------------
# Internal failure codes (spec 0043 #14)
# ---------------------------------------------------------------------------
SBIEPAY_DISABLED = "SBIEPAY_DISABLED"
SBIEPAY_INVALID_CONFIGURATION = "SBIEPAY_INVALID_CONFIGURATION"
SBIEPAY_UNSUPPORTED_CURRENCY = "SBIEPAY_UNSUPPORTED_CURRENCY"
SBIEPAY_AMOUNT_INVALID = "SBIEPAY_AMOUNT_INVALID"
SBIEPAY_AMOUNT_INCONSISTENT = "SBIEPAY_AMOUNT_INCONSISTENT"
SBIEPAY_ACCOUNT_UNMAPPED = "SBIEPAY_ACCOUNT_UNMAPPED"
SBIEPAY_CALLBACK_MALFORMED = "SBIEPAY_CALLBACK_MALFORMED"
SBIEPAY_MERCHANT_MISMATCH = "SBIEPAY_MERCHANT_MISMATCH"
SBIEPAY_RESPONSE_DECRYPT_FAILED = "SBIEPAY_RESPONSE_DECRYPT_FAILED"
SBIEPAY_VERIFY_TIMEOUT = "SBIEPAY_VERIFY_TIMEOUT"
SBIEPAY_VERIFY_UNAVAILABLE = "SBIEPAY_VERIFY_UNAVAILABLE"
SBIEPAY_VERIFY_MALFORMED = "SBIEPAY_VERIFY_MALFORMED"
SBIEPAY_VERIFY_REJECTED = "SBIEPAY_VERIFY_REJECTED"
SBIEPAY_PAYMENT_FAILED = "SBIEPAY_PAYMENT_FAILED"
SBIEPAY_EXPIRED = "SBIEPAY_EXPIRED"
SBIEPAY_ABORTED = "SBIEPAY_ABORTED"
SBIEPAY_REVERSED = "SBIEPAY_REVERSED"
SBIEPAY_SUCCESS_INCOMPLETE = "SBIEPAY_SUCCESS_INCOMPLETE"
SBIEPAY_UNKNOWN_STATUS = "SBIEPAY_UNKNOWN_STATUS"
# A DV record names a different order number or merchant id than the one queried;
# its outcome is never applied (defence in depth, spec 0043 #6.1).
SBIEPAY_RECORD_MISMATCH = "SBIEPAY_RECORD_MISMATCH"

# Safe, user-presentable message kept on ``ProviderStatus.failure_message``; the
# raw SBIePay status description only ever goes to the log line (spec 0043 #14).
FAILURE_MESSAGE = "The payment could not be completed at SBIePay."

# ---------------------------------------------------------------------------
# Structured log events (spec 0043 #16)
# ---------------------------------------------------------------------------
LOGGER_NAME = "addon.sbiepay_payment_gateway"
EVENT_REQUEST_BUILT = "SBIEPAY_REQUEST_BUILT"
EVENT_CALLBACK_RECEIVED = "SBIEPAY_CALLBACK_RECEIVED"
EVENT_VERIFY_REQUEST = "SBIEPAY_VERIFY_REQUEST"
EVENT_VERIFY_RESPONSE = "SBIEPAY_VERIFY_RESPONSE"
