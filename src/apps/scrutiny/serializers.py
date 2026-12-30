"""Scrutiny and registration API serializers (spec 0024 #7, #8).

Request serializers validate bodies and query parameters; the services apply
the business rules. Response serializers render the read models of
``selectors`` (plain dicts), so their shapes are documented in Swagger.
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.cases.models import CaseStatus, ParticipantRole, PhysicalSignReason
from apps.cases.services.case_types import ModeOfService, NonDeliveryReason, ReturnReason

from . import errors, ports, selectors
from .enums import DocumentIssue, FlagStatus, FlagTarget, ResponseKind, RoundDecision, RoundStage

# Requests


class ScrutinyListQuerySerializer(serializers.Serializer):
    """Query parameters of the scrutiny list (#7.1)."""

    tab = serializers.ChoiceField(choices=selectors.TABS, default="registry")
    claimed = serializers.ChoiceField(choices=selectors.CLAIMED, default="anyone")
    search = serializers.CharField(required=False, allow_blank=True, default="")
    establishment = serializers.UUIDField(required=False, allow_null=True, default=None)


class RegistrationListQuerySerializer(serializers.Serializer):
    """Query parameters of the registration list (#7.3)."""

    search = serializers.CharField(required=False, allow_blank=True, default="")
    ordering = serializers.ChoiceField(
        choices=tuple(selectors.REGISTRATION_ORDERING), default="-waiting_days"
    )
    establishment = serializers.UUIDField(required=False, allow_null=True, default=None)


class DocumentIssueSerializer(serializers.Serializer):
    """A document issue saved with a field flag (*Save both*)."""

    document_id = serializers.UUIDField()
    reason_code = serializers.ChoiceField(
        choices=DocumentIssue.choices, required=False, allow_blank=True, default=""
    )
    note = serializers.CharField(required=False, allow_blank=True, default="")


class FlagCreateSerializer(serializers.Serializer):
    """POST /scrutiny/cases/{case_id}/flags/ (#8.1)."""

    target_type = serializers.ChoiceField(choices=FlagTarget.choices)
    target_ref = serializers.CharField(max_length=128)
    note = serializers.CharField(required=False, allow_blank=True, default="")
    reason_code = serializers.ChoiceField(
        choices=DocumentIssue.choices, required=False, allow_blank=True, default=""
    )
    document_issue = DocumentIssueSerializer(required=False, allow_null=True, default=None)


class FlagRaiseAgainSerializer(serializers.Serializer):
    """POST /scrutiny/cases/{case_id}/flags/{flag_id}/raise-again/ (#4.5); omitted keeps the earlier one."""

    note = serializers.CharField(required=False, allow_blank=True)
    reason_code = serializers.ChoiceField(
        choices=DocumentIssue.choices, required=False, allow_blank=True
    )


class FlagUpdateSerializer(serializers.Serializer):
    """PATCH /scrutiny/cases/{case_id}/flags/{flag_id}/: a draft's note or reason."""

    note = serializers.CharField(required=False, allow_blank=True)
    reason_code = serializers.ChoiceField(
        choices=DocumentIssue.choices, required=False, allow_blank=True
    )


class MoveOnSerializer(serializers.Serializer):
    """Forward or register at Scrutiny (#4.4)."""

    # Optional where the establishment has one courtroom.
    courtroom_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    # Optional where the state has one registration type.
    registration_type = serializers.CharField(
        required=False, allow_blank=True, max_length=32, default=""
    )


class RegisterSerializer(serializers.Serializer):
    """Register at Registration (#6.1); Forward's courtroom and type are kept unless changed."""

    # Omitted: Forward's courtroom, while still active (SCR-16).
    courtroom_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    registration_type = serializers.CharField(
        required=False, allow_blank=True, max_length=32, default=""
    )


class RegistrationSendBackSerializer(serializers.Serializer):
    """Send back at Registration (#6.2): one overall comment, never flags (``REF-02``)."""

    comment = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        """Refuse field marking, which only Scrutiny sends back."""
        if "flags" in self.initial_data:
            raise errors.SEND_BACK_COMMENT_REQUIRED.validation_error(
                {"flags": [errors.SEND_BACK_COMMENT_REQUIRED.message]}
            )
        return attrs


class ExplainSerializer(serializers.Serializer):
    """POST /cases/{case_id}/corrections/flags/{flag_id}/explain/ (#5.2)."""

    note = serializers.CharField(required=False, allow_blank=True, default="")


# Responses: shared pieces


class PersonSerializer(serializers.Serializer):
    """A court user or filer, by name."""

    id = serializers.UUIDField()
    name = serializers.CharField()


class NamedSerializer(serializers.Serializer):
    """A courtroom."""

    id = serializers.UUIDField()
    name = serializers.CharField()


class RegistrationTypeSerializer(serializers.Serializer):
    """One of the state's registration types (``SCR-13``)."""

    code = serializers.CharField()
    label = serializers.CharField()


class CaseTypeSerializer(serializers.Serializer):
    """A case type key and its label."""

    key = serializers.CharField()
    label = serializers.CharField()


class FlagResponseSerializer(serializers.Serializer):
    """The filer's answer to a flag (#3.6)."""

    kind = serializers.ChoiceField(choices=ResponseKind.choices)
    note = serializers.CharField()
    value_after = serializers.JSONField(allow_null=True)
    value_after_label = serializers.CharField(
        allow_null=True,
        help_text="A drop-down value's label; null otherwise, and under a section flag.",
    )
    document_id = serializers.UUIDField(allow_null=True)
    responded_at = serializers.DateTimeField()
    contested = serializers.BooleanField(help_text="Explained without a change.")


class FlagHistorySerializer(serializers.Serializer):
    """An earlier flag this one raises again."""

    flag_id = serializers.UUIDField()
    round = serializers.IntegerField()
    stage = serializers.ChoiceField(choices=RoundStage.choices)
    note = serializers.CharField()
    status = serializers.ChoiceField(choices=FlagStatus.choices)
    responses = FlagResponseSerializer(many=True)


class FlagSerializer(serializers.Serializer):
    """A flag, with the filer's answers and the earlier flags it raises again."""

    id = serializers.UUIDField()
    target_type = serializers.ChoiceField(choices=FlagTarget.choices)
    target_ref = serializers.CharField()
    target_label = serializers.CharField()
    section_id = serializers.CharField()
    reason_code = serializers.CharField()
    note = serializers.CharField()
    value_at_flag = serializers.JSONField(allow_null=True)
    value_at_flag_label = serializers.CharField(
        allow_null=True, help_text="A drop-down value's label; null otherwise."
    )
    status = serializers.ChoiceField(choices=FlagStatus.choices)
    auto_marked_by = serializers.UUIDField(allow_null=True)
    linked_flag = serializers.UUIDField(allow_null=True)
    carried_from = serializers.UUIDField(allow_null=True)
    resolved_at = serializers.DateTimeField(allow_null=True)
    responses = FlagResponseSerializer(many=True)
    history = FlagHistorySerializer(many=True, help_text="Earlier copies, newest first.")


class RoundSerializer(serializers.Serializer):
    """A round after an action on it."""

    id = serializers.UUIDField()
    stage = serializers.ChoiceField(choices=RoundStage.choices)
    number = serializers.IntegerField()
    started_by = PersonSerializer(allow_null=True)
    started_at = serializers.DateTimeField(allow_null=True)
    decision = serializers.ChoiceField(choices=RoundDecision.choices, allow_blank=True)
    decided_at = serializers.DateTimeField(allow_null=True)
    courtroom_id = serializers.UUIDField(allow_null=True)
    registration_type = serializers.CharField()


class ScrutinyDecisionSerializer(serializers.Serializer):
    """The decided round and where it left the case."""

    round = RoundSerializer()
    case_status = serializers.ChoiceField(choices=CaseStatus.choices)
    case_number = serializers.CharField(allow_null=True)
    workflow_version = serializers.IntegerField()


# Responses: lists (#7.1, #7.3)


class ScrutinyRowSerializer(serializers.Serializer):
    """One row of the scrutiny list."""

    case_id = serializers.UUIDField()
    filing_number = serializers.CharField(allow_null=True)
    parties = serializers.CharField()
    case_type = CaseTypeSerializer()
    stage = serializers.ChoiceField(choices=selectors.LIST_STAGES)
    stage_label = serializers.CharField()
    reason = serializers.CharField()
    advocate = serializers.CharField(allow_null=True)
    # The officer working it. ``with`` is a keyword, so it is declared this way.
    locals()["with"] = PersonSerializer(allow_null=True)
    waiting_days = serializers.IntegerField()
    round = serializers.IntegerField()
    task_id = serializers.UUIDField(allow_null=True)


class RegistrationRowSerializer(serializers.Serializer):
    """One row of the registration list."""

    case_id = serializers.UUIDField()
    case_name = serializers.CharField()
    filing_number = serializers.CharField(allow_null=True)
    advocates = serializers.ListField(child=serializers.CharField())
    days_since_submitted = serializers.IntegerField(allow_null=True)
    days_since_cleared = serializers.IntegerField()
    courtroom = NamedSerializer(allow_null=True)
    registration_type = serializers.CharField()
    round = serializers.IntegerField()


# Responses: scrutiny detail (#7.2)


class DetailCaseSerializer(serializers.Serializer):
    """The detail's header."""

    id = serializers.UUIDField()
    filing_number = serializers.CharField(allow_null=True)
    parties = serializers.CharField()
    submitted_at = serializers.DateField(allow_null=True)
    advocate = serializers.CharField(allow_null=True)


class DetailRoundSerializer(serializers.Serializer):
    """The round on screen."""

    id = serializers.UUIDField()
    stage = serializers.ChoiceField(choices=RoundStage.choices)
    number = serializers.IntegerField()
    started_by = PersonSerializer(allow_null=True)
    summary = serializers.CharField(help_text='"3 rounds · 1 item open since 7 Jul"')


class FieldSerializer(serializers.Serializer):
    """One filed value and the document it was read from."""

    ref = serializers.CharField()
    label = serializers.CharField()
    value = serializers.JSONField(allow_null=True)
    value_label = serializers.CharField(
        allow_null=True, help_text="A drop-down value's label; null otherwise."
    )
    declaration = serializers.CharField(
        allow_null=True,
        help_text="What the filer declared instead of giving the value; null otherwise.",
    )
    source_document_id = serializers.UUIDField(allow_null=True)
    flaggable = serializers.BooleanField(
        help_text="False for a computed date, marked only through the date chain (#3.3)."
    )
    flag_id = serializers.UUIDField(allow_null=True)


class FieldGroupSerializer(serializers.Serializer):
    """The fields of one record: *Cheque 1*, or the section itself."""

    title = serializers.CharField()
    fields = FieldSerializer(many=True)


class SectionSerializer(serializers.Serializer):
    """A section of the filing form."""

    id = serializers.CharField()
    title = serializers.CharField()
    groups = FieldGroupSerializer(many=True)


class BundleItemSerializer(serializers.Serializer):
    """One numbered document of the case bundle."""

    no = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=("GENERATED", "SCAN"))
    name = serializers.CharField()
    document_id = serializers.UUIDField(
        allow_null=True,
        help_text="The uploaded case document; null for a generated one, which is a page of "
        "the signed complaint at GET /cases/{case_id}/complaint-pdf/.",
    )
    page = serializers.IntegerField(
        allow_null=True,
        help_text="Generated only: its page in the signed complaint (the affidavit's "
        "signature page).",
    )
    poor_scan = serializers.BooleanField()
    flag_id = serializers.UUIDField(allow_null=True)


class AlertSerializer(serializers.Serializer):
    """An advisory check; never blocks an action (``SCR-05a``)."""

    code = serializers.CharField()
    severity = serializers.ChoiceField(choices=("INFO", "WARNING"))
    field_refs = serializers.ListField(child=serializers.CharField())
    message = serializers.CharField()


class RaisedLastRoundSerializer(FlagSerializer):
    """A flag the previous round sent back, with the filer's answer (#4.5)."""

    raised_again_flag_id = serializers.UUIDField(
        allow_null=True, help_text="Its draft in this round when raised again, else null."
    )


class DetailFlagsSerializer(serializers.Serializer):
    """The round's flags, as the *Raised with* panel splits them."""

    draft = FlagSerializer(many=True, help_text="This round's drafts, new or raised again.")
    raised_last_round = RaisedLastRoundSerializer(many=True)


class FieldChangeSerializer(serializers.Serializer):
    """A field the last correction changed, with its value before and after (``SCR-17``)."""

    ref = serializers.CharField()
    label = serializers.CharField()
    section_id = serializers.CharField()
    before = serializers.JSONField(
        allow_null=True, help_text="When the case was sent back; null when it had none."
    )
    before_label = serializers.CharField(
        allow_null=True, help_text="A drop-down value's label; null otherwise."
    )
    after = serializers.JSONField(
        allow_null=True, help_text="Now; null when cleared or no longer applicable."
    )
    after_label = serializers.CharField(
        allow_null=True, help_text="A drop-down value's label; null otherwise."
    )


class PaperUploadSerializer(serializers.Serializer):
    """Why the case was signed on a physically signed copy, and when (``SCR-15``)."""

    reason = serializers.ChoiceField(choices=PhysicalSignReason.choices)
    reason_note = serializers.CharField(
        allow_blank=True, help_text="The filer's own words, mainly for Something else."
    )
    given_at = serializers.DateTimeField(help_text="When the signed copy was uploaded.")


class ScrutinyDetailSerializer(serializers.Serializer):
    """GET /scrutiny/cases/{case_id}/."""

    case = DetailCaseSerializer()
    round = DetailRoundSerializer()
    sections = SectionSerializer(many=True)
    bundle = BundleItemSerializer(many=True)
    oaths = serializers.ListField(
        child=serializers.DictField(), required=False, help_text="Only where an oath is required."
    )
    paper_upload = PaperUploadSerializer(
        required=False, help_text="Only when the case was signed on a physically signed copy."
    )
    checklist = serializers.ListField(child=serializers.CharField())
    alerts = AlertSerializer(many=True)
    courtroom = NamedSerializer(
        allow_null=True, help_text="Pre-filled: an earlier choice, if active."
    )
    courtrooms = NamedSerializer(many=True)
    registration_types = RegistrationTypeSerializer(many=True)
    flags = DetailFlagsSerializer()
    field_changes = FieldChangeSerializer(
        many=True,
        help_text="Every field changed since the previous round's send back, flagged or not, "
        "except a party's. Empty unless this round is open and the previous one sent the case back.",
    )
    allowed_actions = serializers.ListField(child=serializers.CharField())
    workflow_version = serializers.IntegerField()


# Responses: registration detail (#7.4)


class RoundBriefSerializer(serializers.Serializer):
    """One round, for *Show rounds*."""

    id = serializers.UUIDField()
    stage = serializers.ChoiceField(choices=RoundStage.choices)
    number = serializers.IntegerField()
    started_by = PersonSerializer(allow_null=True)
    decision = serializers.CharField()
    decided_by = PersonSerializer(allow_null=True)
    decided_at = serializers.DateTimeField(allow_null=True)
    item_count = serializers.IntegerField()


class ScrutinyBlockSerializer(serializers.Serializer):
    """Who cleared the case at Scrutiny, and how long it took."""

    cleared_by = PersonSerializer(allow_null=True)
    round_count = serializers.IntegerField()
    days_taken = serializers.IntegerField()
    rounds = RoundBriefSerializer(many=True)


class TimelineLineSerializer(serializers.Serializer):
    """One step of the *Register case* timeline."""

    step = serializers.CharField()
    date = serializers.DateField(allow_null=True)
    cheque_index = serializers.IntegerField(
        allow_null=True, help_text="A cheque's step: its place in `summary.cheques`; else null."
    )
    notice_index = serializers.IntegerField(
        allow_null=True,
        help_text="A demand notice's step: its place in `summary.demand_notices`; else null.",
    )
    qualifier = serializers.CharField(allow_null=True)
    warning = serializers.BooleanField()


class RegistrationCaseSerializer(serializers.Serializer):
    """The registration detail's header."""

    id = serializers.UUIDField()
    filing_number = serializers.CharField(allow_null=True)
    parties = serializers.CharField()
    submitted_at = serializers.DateField(allow_null=True)
    advocates = serializers.ListField(child=serializers.CharField())


@extend_schema_field(OpenApiTypes.NUMBER)
class _FiledNumberField(serializers.Field):
    """A number as the filing stored it: a whole amount stays a whole number."""

    def to_representation(self, value):
        return value

    def to_internal_value(self, data):
        raise NotImplementedError


class SummaryPartySerializer(serializers.Serializer):
    """A complainant: a person by their own name, an institution by its name."""

    type = serializers.ChoiceField(choices=(ports.INDIVIDUAL, ports.INSTITUTION))
    name = serializers.CharField(allow_null=True)


class SummaryPersonResponsibleSerializer(serializers.Serializer):
    """A person responsible for an accused institution (efiling ``ACC-14``, ``ACC-15``)."""

    name = serializers.CharField(allow_null=True)
    designation = serializers.CharField(allow_null=True)


class SummaryAccusedSerializer(SummaryPartySerializer):
    """An accused; an institution lists its persons responsible (``SYN-2a``)."""

    persons_responsible = SummaryPersonResponsibleSerializer(
        many=True, help_text="Empty for an individual."
    )


class SummaryPartiesSerializer(serializers.Serializer):
    """Every complainant and accused in filing order; an institution once."""

    complainants = SummaryPartySerializer(many=True)
    accused = SummaryAccusedSerializer(many=True)


class SummaryDrawnOnSerializer(serializers.Serializer):
    """The drawer's bank, branch and account the cheque is drawn on."""

    bank = serializers.CharField(allow_null=True)
    branch = serializers.CharField(allow_null=True)
    account_number = serializers.CharField(allow_null=True)


class SummaryDishonourSerializer(serializers.Serializer):
    """From the cheque's return memo."""

    presented_on = serializers.DateField(allow_null=True)
    returned_on = serializers.DateField(allow_null=True)
    return_reason = serializers.ChoiceField(choices=ReturnReason.choices, allow_null=True)
    return_reason_label = serializers.CharField(allow_null=True)


class SummaryDemandNoticeSerializer(serializers.Serializer):
    """A demand notice: its delivery and reply, or how it came back when not delivered."""

    dispatched_on = serializers.DateField(allow_null=True)
    mode = serializers.ChoiceField(choices=ModeOfService.choices, allow_null=True)
    mode_label = serializers.CharField(allow_null=True)
    tracking_number = serializers.CharField(allow_null=True)
    delivered = serializers.BooleanField(allow_null=True)
    delivered_on = serializers.DateField(allow_null=True, help_text="Null unless delivered.")
    replied = serializers.BooleanField(allow_null=True, help_text="Null unless delivered.")
    returned_on = serializers.DateField(allow_null=True, help_text="Null unless not delivered.")
    non_delivery_reason = serializers.ChoiceField(
        choices=NonDeliveryReason.choices,
        allow_null=True,
        help_text="Null unless not delivered.",
    )
    non_delivery_reason_label = serializers.CharField(
        allow_null=True, help_text="Null unless not delivered."
    )


class SummaryChequeSerializer(serializers.Serializer):
    """One cheque and its dishonour."""

    cheque_date = serializers.DateField(allow_null=True)
    amount = _FiledNumberField(allow_null=True, help_text="Rupees, as filed.")
    number = serializers.CharField(allow_null=True)
    drawn_on = SummaryDrawnOnSerializer()
    dishonour = SummaryDishonourSerializer()


class SummaryJurisdictionSerializer(serializers.Serializer):
    """The branch that grounds jurisdiction under s.142(2) (efiling ``JUR-1``)."""

    branch_of = serializers.ChoiceField(
        choices=(
            (ParticipantRole.COMPLAINANT.value, "Complainant's branch"),
            (ParticipantRole.ACCUSED.value, "Accused's branch"),
        ),
        allow_null=True,
        help_text="Whose branch: the complainant's when the payee deposited the cheque, "
        "otherwise the accused's (cheque 1's).",
    )
    bank_branch = serializers.CharField(allow_null=True)
    police_station = serializers.CharField(allow_null=True)


class SummaryOtherComplaintSerializer(serializers.Serializer):
    """Another complaint pending between the parties (efiling ``JUR-7``, ``JUR-8``)."""

    court = serializers.CharField(allow_null=True)
    case_number = serializers.CharField(allow_null=True)


class SummaryCauseOfActionSerializer(serializers.Serializer):
    """Its date, jurisdiction and other complaints between the same parties."""

    arose_on = serializers.DateField(allow_null=True)
    jurisdiction = SummaryJurisdictionSerializer()
    other_complaints_pending = serializers.BooleanField(allow_null=True)
    other_complaints = SummaryOtherComplaintSerializer(
        many=True, help_text="Empty unless other complaints are pending."
    )


class SummaryPrayerSerializer(serializers.Serializer):
    """The relief sought, as rich text."""

    final_relief = serializers.CharField(allow_null=True)
    interim_relief = serializers.CharField(allow_null=True)


class RegistrationSummarySerializer(serializers.Serializer):
    """The synopsis of a forwarded case (efiling §15)."""

    parties = SummaryPartiesSerializer()
    cheques = SummaryChequeSerializer(many=True)
    demand_notices = SummaryDemandNoticeSerializer(
        many=True,
        help_text="Each demand notice once, in filing order. A notice is tied to no cheque: "
        "one may cover several cheques, and the counts may differ (`SYN-14…21`).",
    )
    cause_of_action = SummaryCauseOfActionSerializer()
    prayer = SummaryPrayerSerializer()


class RegistrationDetailSerializer(serializers.Serializer):
    """GET /registration/cases/{case_id}/."""

    case = RegistrationCaseSerializer()
    summary = RegistrationSummarySerializer()
    scrutiny = ScrutinyBlockSerializer()
    timeline = TimelineLineSerializer(many=True)
    courtroom = NamedSerializer(allow_null=True, help_text="Pre-filled: Forward's, if active.")
    courtrooms = NamedSerializer(many=True)
    registration_type = serializers.CharField()
    registration_types = RegistrationTypeSerializer(many=True)
    allowed_actions = serializers.ListField(child=serializers.CharField())
    workflow_version = serializers.IntegerField()


# Responses: history and correction (#7.5, #7.6)


class HistoryAnswerSerializer(serializers.Serializer):
    """How the filer answered an item in that round."""

    kind = serializers.ChoiceField(choices=ResponseKind.choices, allow_null=True)
    text = serializers.CharField(
        help_text='"corrected 13 Jul", "to be recorded again at signing", "not answered"'
    )
    at = serializers.DateTimeField(allow_null=True)
    note = serializers.CharField(allow_blank=True, help_text="The explanation, if explained.")


class HistoryItemSerializer(serializers.Serializer):
    """One item of a send back: what was wrong and the answer."""

    flag_id = serializers.UUIDField()
    target_type = serializers.ChoiceField(choices=FlagTarget.choices)
    target_ref = serializers.CharField(help_text="As on the flag: the field ref, section or id.")
    target_label = serializers.CharField()
    reason_code = serializers.CharField(allow_blank=True)
    note = serializers.CharField(allow_blank=True)
    value_at_flag = serializers.JSONField(allow_null=True)
    value_at_flag_label = serializers.CharField(
        allow_null=True, help_text="A drop-down value's label; null otherwise."
    )
    answer = HistoryAnswerSerializer()


class HistoryEntrySerializer(serializers.Serializer):
    """One line of the round timeline."""

    kind = serializers.CharField()
    at = serializers.DateTimeField()
    text = serializers.CharField()
    round = serializers.IntegerField(allow_null=True)
    stage = serializers.CharField(allow_null=True)
    comment = serializers.CharField(required=False)
    items = HistoryItemSerializer(
        many=True, required=False, help_text="A send back at Scrutiny: the items it raised."
    )


class HistorySerializer(serializers.Serializer):
    """GET /scrutiny/cases/{case_id}/history/ and the filer's /cases/{case_id}/scrutiny-history/."""

    summary = serializers.CharField()
    entries = HistoryEntrySerializer(many=True)


class CorrectionItemSerializer(serializers.Serializer):
    """A raised item, as the filing side corrects it."""

    id = serializers.UUIDField()
    target_type = serializers.ChoiceField(choices=FlagTarget.choices)
    target_ref = serializers.CharField()
    target_label = serializers.CharField()
    section_id = serializers.CharField()
    reason_code = serializers.CharField()
    note = serializers.CharField()
    status = serializers.ChoiceField(choices=FlagStatus.choices)
    auto_marked_by = serializers.UUIDField(allow_null=True)
    response = FlagResponseSerializer(allow_null=True)
    open = serializers.BooleanField(help_text="Whether its target may be changed now.")
    answers = serializers.ListField(
        child=serializers.ChoiceField(choices=ResponseKind.choices),
        help_text="Answers given directly: EXPLAINED for every item; an oath also WILL_RERECORD.",
    )


class CorrectionsSerializer(serializers.Serializer):
    """GET /cases/{case_id}/corrections/."""

    open = serializers.BooleanField()
    mode = serializers.ChoiceField(choices=("MARKED", "ALL"), allow_null=True)
    round = serializers.IntegerField(allow_null=True)
    comment = serializers.CharField(allow_blank=True)
    open_refs = serializers.ListField(
        child=serializers.CharField(),
        help_text=(
            "Field refs the filer may change now: the flagged ones, the fields their answers "
            "control and the condonation reason a late filing needs. Never a computed date or "
            "delay (JUR-9, JUR-10, JUR-11), which the filer cannot edit. Empty when mode is ALL, "
            "which opens everything except the oath."
        ),
    )
    open_sections = serializers.ListField(
        child=serializers.CharField(),
        help_text="Section codes open as a whole (LDN): any value, and adding or removing an item.",
    )
    open_records = serializers.ListField(
        child=serializers.CharField(),
        help_text="Parties open as a whole (ACC[1]): any of that party's values.",
    )
    open_advocates = serializers.ListField(
        child=serializers.UUIDField(),
        help_text=(
            "Complainants who stopped appearing in person in this correction: "
            "their advocates and vakalatnama may be added."
        ),
    )
    open_poa = serializers.ListField(
        child=serializers.UUIDField(),
        help_text=(
            "Complainants who gave a power of attorney in this correction: their POA "
            "holder, the holder's ID card and the POA document may be added."
        ),
    )
    flags = CorrectionItemSerializer(many=True)
    document_issues = CorrectionItemSerializer(many=True)


class ResubmittedSerializer(serializers.Serializer):
    """Where a resubmitted case went."""

    case_status = serializers.ChoiceField(choices=CaseStatus.choices)
    workflow_version = serializers.IntegerField()
