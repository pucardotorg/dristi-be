"""Case filing API error codes (domain 07, spec 0000 section 9, spec 0021)."""

from rest_framework.exceptions import ErrorDetail

from apps.api.errors import define


def coded(error, message=None):
    """Return one message carrying ``error``'s code, for a dict of field errors.

    For a ``ValidationError`` whose fields fail different rules, where
    ``ErrorCode.validation_error()`` would give every field the same code.
    """
    return ErrorDetail(message or error.message, code=error.code)


# Every write is refused once the case has left DRAFT_IN_PROGRESS (spec 0021 §7).
CASE_NOT_EDITABLE = define(
    "E07001", "This case has been submitted and can no longer be changed.", status=409
)
# A known document type, evidence type or details section that this case's type
# does not take; GET /case-types/{case_type} lists what it does.
NOT_ACCEPTED_FOR_CASE_TYPE = define("E07002", "Not accepted for this case type.")
# Evidence can only link to an active document of its own case.
DOCUMENT_NOT_ON_CASE = define("E07003", "No active document with this id on this case.")

# Lifecycle (spec 0021 §7)
INVALID_STATUS_TRANSITION = define(
    "E07004", "The case is not in a status this step can start from.", status=409
)
# Reported once per missing item, each on the part of the filing it concerns.
FILING_INCOMPLETE = define("E07005", "The filing is incomplete.")
SIGNATURES_PENDING = define("E07006", "Every required signatory must sign first.")

# Signing (spec 0021 §8)
ALREADY_SIGNED = define("E07007", "This signatory has already signed.", status=409)
NOT_A_SIGNER = define("E07008", "Only complainants and POA holders sign the filing.")
SIGNATURE_NOT_FOUND = define(
    "E07009", "This document is not an e-signed copy of this case's filing."
)

# References within one case
# Also for a participant who has been removed: "Must be an active participant."
PARTICIPANT_NOT_ON_CASE = define("E07010", "Must be a participant of the same case.")
DUPLICATE_PARTICIPANT = define("E07011", "Each party may be listed only once.")

# Who may take part, and how (spec 0020 §4–6, spec 0021 §4)
INSTITUTION_NOT_ALLOWED = define(
    "E07012", "Only a complainant or an accused may be an institution."
)
# The message names the party and role: "This person is already a complainant …".
ROLE_ALREADY_HELD = define("E07013", "This party already holds this role on this case.")
# Also for an advocate: "An advocate cannot represent both a complainant and an accused."
BOTH_SIDES = define("E07014", "A party cannot be both a complainant and an accused on a case.")
# Retired with witnesses called by a party (now by a side); kept so the number
# is never reused (spec 0000 §9.2).
CALLS_ACTIVE_WITNESS = define(
    "E07015", "Cannot be removed while an active witness is called by them."
)
# The message names the role needed: "Must be a POA holder." …
WRONG_ROLE = define("E07016", "Must be a complainant or an accused.")
# Retired, as E07015: replaced by WITNESS_ALREADY_ON_SIDE.
WITNESS_ALREADY_CALLED = define("E07017", "This person is already a witness called by this party.")
SELF_REPRESENTATION = define("E07018", "A party cannot act for themselves.")
SELF_AS_ACCUSED = define("E07019", "You cannot name yourself as accused.")
ALREADY_ACTING = define("E07020", "This holder or advocate already acts for this party.")
ADVOCATE_NOT_APPROVED = define("E07021", "Must be an approved advocate.")
PARTY_IN_PERSON = define("E07022", "A party appearing in person cannot be given an advocate.")

# Request bodies
# The message names who the field is for: "Only for a witness." …
FIELD_NOT_APPLICABLE = define("E07023", "This field does not apply to this participant.")
FIELD_NOT_ACCEPTED = define("E07024", "This field is not accepted.")
PERSON_AND_SELF = define("E07025", "Send either person or self, not both.")

# Signing, continued (spec 0021 §8)
SIGNATURE_ALREADY_USED = define(
    "E07026", "This signed document is already recorded for another participant."
)
SIGNED_BY_SOMEONE_ELSE = define("E07027", "This document was e-signed by someone else.")
SIGNED_BEFORE_SUBMISSION = define(
    "E07028", "This document was e-signed before the case was submitted for signing."
)

# Correction (spec 0024 #5.1): a case sent back accepts writes only inside the
# scope the court opened. The field is the part of the request outside it.
FIELD_NOT_OPEN_FOR_CORRECTION = define(
    "E07029", "This part of the filing is not open for correction.", status=409
)
# An evidence write whose derived details (the cause of action, from the demand
# notices) the details section would refuse, such as a cause of action after
# the complaint filing date. The message names the derived value and the rule.
DERIVED_DETAILS_CONFLICT = define(
    "E07051", "This change would make the case details contradict each other.", status=409
)

# Document links (spec 0021 §3, §5)
# A cheque's scan must be a bounced cheque, a proof of dispatch must belong to
# a demand notice, and so on.
DOCUMENT_TYPE_MISMATCH = define("E07030", "This document's type does not fit what it is linked to.")
DOCUMENT_LINK_NOT_ALLOWED = define("E07031", "This document type cannot be linked here.")
EVIDENCE_NOT_ON_CASE = define("E07032", "No active evidence with this id on this case.")

# Witnesses (spec 0020 §4.5)
WITNESS_ALREADY_ON_SIDE = define("E07033", "This person is already a witness for this side.")

# Contacts (spec 0020 §4.6)
DUPLICATE_CONTACT = define("E07034", "This contact is given more than once.")

# Evidence scans (spec 0020 §11.4): each item is filed with a scan of its own.
SCAN_ALREADY_LINKED = define(
    "E07035", "This document is already the scan of another evidence item."
)

# The complaint PDF to sign: the complaint and every uploaded document as one
# file (efiling DOC-07, signing-methods SGM-03), signed on one chained file.
DOCUMENT_NOT_APPENDABLE = define(
    "E07036", "This uploaded document cannot be added to the complaint PDF; replace it."
)
SIGNING_FILE_TOO_LARGE = define(
    "E07037", "The complaint PDF with its documents is too large to sign."
)
SIGNED_OLDER_VERSION = define(
    "E07038", "This signature was made on an older version of the filing; sign the latest one."
)
SIGNING_IN_PROGRESS = define(
    "E07039", "A signature on this case is in progress; try again once it finishes.", status=409
)

# Filing fees (efiling §19, payment-logic.md)
# The state's fee rules are missing, inactive or broken: the bill cannot be
# drawn, so the case does not move on unpaid.
FILING_FEES_NOT_CONFIGURED = define(
    "E07040", "Filing fees cannot be worked out right now; try again later.", status=503
)
# Upfront process payment is off in this state (payment-logic.md PMT-06).
UPFRONT_NOT_OFFERED = define(
    "E07041", "Upfront process payment is not offered in this state.", status=409
)
# A choice of rounds or addresses that cannot be billed (efiling PAY-10, PAY-12).
UPFRONT_SELECTION_INVALID = define("E07042", "This upfront process choice cannot be billed.")
# The filing bill is open and unpaid; it is paid through apps.payments.
PAYMENT_PENDING = define("E07043", "The filing fee has not been paid yet.", status=409)

# Physical signing (efiling SIG-01/02, SIG-04, SIG-05, SIG-10).
WRONG_SIGNING_OPTION = define(
    "E07044", "This step does not apply to how this case is being signed.", status=409
)
SIGNED_COPY_NOT_UPLOADED = define("E07045", "Upload the physically signed copy first.", status=409)
SIGN_CONFIRMATION_INVALID = define("E07046", "The code is wrong or has expired.")
ALREADY_CONFIRMED = define("E07047", "This signatory has already confirmed.", status=409)
# A resend for a signatory with no mobile number on the case: nothing can be sent.
SIGNATORY_HAS_NO_MOBILE = define(
    "E07050", "This signatory has no mobile number on the case to send the code to.", status=409
)

# Advocate signing (spec 0044, efiling SIG-03, DOC-02).
# The state's ADVOCATE_SIGNING business rule is missing, inactive or broken:
# who must sign cannot be decided, so the case does not enter signing.
ADVOCATE_SIGNING_RULE_UNAVAILABLE = define(
    "E07052", "Who must sign cannot be worked out right now; try again later.", status=503
)
# The representation's advocate has no signature block this round.
NOT_A_SIGNING_ADVOCATE = define("E07053", "This advocate does not sign this filing.")
# The complainants this advocate signs for are already covered by another
# advocate's signature (spec 0041 D11, spec 0044 #6).
ADVOCATE_SIGNATURE_NOT_NEEDED = define(
    "E07054", "Another advocate has already signed for these complainants.", status=409
)
# The advocate of a signing slot is no longer approved, their account is
# inactive, or it is a clerk's (ROLE-07, ROLE-08): they cannot sign, on paper
# as digitally. The filer returns the case to draft and replaces them.
ADVOCATE_CANNOT_SIGN = define("E07055", "This advocate can no longer sign the filing.", status=409)
# Paper signing with confirmation off: the advocates the filer says signed the
# uploaded copy do not meet the state's rule (spec 0044 #9, spec 0041 D11).
ADVOCATES_DO_NOT_COVER = define(
    "E07056", "The advocates named do not cover every complainant the state's rule requires."
)

# Reading a case document's file (spec 0021 §3.2).
DOCUMENT_TOO_LARGE = define("E07048", "This document is too large to download.", status=413)

# Deleting a draft (efiling LIFE-14): only its creator, and only before payment.
NOT_THE_CREATOR = define(
    "E07049", "Only the user who created this filing can delete it.", status=403
)
