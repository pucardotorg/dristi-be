"""Scrutiny and registration error codes (domain 09, spec 0000 section 9, spec 0024 #8.5)."""

from apps.api.errors import define

# Rounds (#4)
ROUND_NOT_OPEN = define("E09001", "This case has no open round at this stage.", status=409)

# Flags (#3.2, #3.5)
FLAG_NOT_DRAFT = define("E09002", "Only a draft flag can be edited or withdrawn.", status=409)
# Reported on target_ref: an unknown field id or record index, section or document.
FLAG_TARGET_UNKNOWN = define("E09003", "This target is not on the case.")
# The screen's "No note — the advocate won't know what to fix".
FLAG_NOTE_REQUIRED = define(
    "E09004",
    "Add a note for the advocate; a document issue needs a reason or a note.",
)
FLAG_DUPLICATE = define("E09009", "This target already has a live flag in this round.", status=409)
# The synopsis and complaint are generated; flag the fields that render into them (DOC-01).
GENERATED_DOCUMENT_NOT_FLAGGABLE = define(
    "E09013", "A generated document cannot be flagged; flag its fields instead."
)
# A date worked out from others is marked through the chain only (#3.3).
COMPUTED_FIELD_NOT_FLAGGABLE = define(
    "E09024", "This date is worked out from the filing; flag the date it comes from instead."
)
# Shown, but the filer cannot yet correct it on its own (``ports.READ_ONLY_FIELDS``).
FIELD_NOT_FLAGGABLE = define(
    "E09025", "This field cannot be flagged on its own; flag its section or document instead."
)
OATH_NOT_REQUIRED = define("E09016", "This state does not require an oath.")
# Raise again takes a raised or answered flag of the previous round, sent back
# at Scrutiny (#4.5).
FLAG_NOT_RAISABLE = define(
    "E09021", "Only a flag sent back in the previous round can be raised again.", status=409
)

# Decisions (#4.3, #4.4, #6)
NOTHING_TO_SEND_BACK = define("E09005", "Flag at least one item before sending the case back.")
# Forward or Register at Scrutiny while a flag is drafted, new or raised again;
# raised with the count in the message (#4.4).
FLAGS_MARKED = define(
    "E09006", "Send the marked flags back or remove them before you continue.", status=409
)
# Forward by someone also allowed to register at the case's establishment, or
# Register at Scrutiny by someone who is not (SCR-11).
ACTION_NOT_FOR_ROLES = define(
    "E09007", "Your roles at this court call for the other action.", status=409
)
# Not allowed the court action at the case's establishment (spec 0029 #10.1).
ROLE_REQUIRED = define("E09008", "You are not allowed this action at this court.", status=403)
# A registration send back is one overall comment and no flags (REF-02).
SEND_BACK_COMMENT_REQUIRED = define(
    "E09010", "Give one overall comment; flags are not sent back from registration."
)
# Reported on courtroom_id: missing, or not a courtroom of the establishment (SCR-16).
COURTROOM_REQUIRED = define("E09017", "Choose a courtroom of this court establishment.")
# Reported on registration_type: missing where the state has several, or unknown (SCR-13).
REGISTRATION_TYPE_REQUIRED = define("E09018", "Choose one of this state's registration types.")
# The number the series gave was taken by a write outside numbering at the same
# moment; the decision is rolled back and can be retried (#6.1).
CASE_NUMBER_TAKEN = define(
    "E09020", "The case number was just taken. Try registering again.", status=409
)

# Routing (#2.5): the ROUTING rule names no active court establishment, so a
# case entering scrutiny has nowhere to go; the move is refused.
SCRUTINY_NOT_CONFIGURED = define(
    "E09019",
    "Scrutiny is not available: no court establishment is set up to receive cases.",
    status=503,
)

# Correction (#5)
EXPLANATION_REQUIRED = define("E09011", "An explanation needs a note.")
NOTHING_TO_RESUBMIT = define("E09012", "Make a change before resubmitting.", status=409)
# A flag sent back at Scrutiny is not answered; raised with the ids (#5.3).
FLAGS_UNANSWERED = define("E09022", "Answer every flag before resubmitting.", status=409)
# Choosing to record again at signing on a flag that is not on an oath (#5.2).
RERECORD_NOT_FOR_TARGET = define("E09023", "Only a flagged oath can be recorded again.")

# Advisory checks (#2.4). Logged, never returned: a failure degrades the detail
# to one CHECKS_UNAVAILABLE alert instead of blocking the screen.
CHECKS_NOT_BOUND = define(
    "E09014", "No active checks rule is bound for this court establishment.", status=500
)
CHECKS_EVALUATION_FAILED = define(
    "E09015", "The checks rule failed or broke its contract.", status=500
)
