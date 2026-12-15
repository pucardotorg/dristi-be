"""Request and response serializers for the eSign APIs (spec 0015 #6)."""

from rest_framework import serializers

from .constants import EntityType
from .models import ESignTransaction
from .services.actions import allowed_actions


class SignPlaceholderSerializer(serializers.Serializer):
    """Where the signature goes on the page (spec 0015 #6.1, spec 0016 #14.1).

    Coordinates are PDF points from the bottom-left of the page. Whether they
    actually fit the document is decided by the PDF Service, which is the only
    component that has the bytes.
    """

    page = serializers.IntegerField(required=False, default=1)
    position = serializers.CharField(required=False, allow_blank=True, max_length=32)
    x = serializers.FloatField(min_value=0)
    y = serializers.FloatField(min_value=0)
    width = serializers.FloatField(min_value=1)
    height = serializers.FloatField(min_value=1)
    reason = serializers.CharField(required=False, allow_blank=True, max_length=255)
    location = serializers.CharField(required=False, allow_blank=True, max_length=255)
    signer_name = serializers.CharField(required=False, allow_blank=True, max_length=255)

    def to_internal_value(self, data):
        """Reject unknown placement keys instead of silently dropping them."""

        if isinstance(data, dict):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                # No key of its own: the parent already files this serializer's
                # errors under ``sign_placeholder``.
                raise serializers.ValidationError(f"Unknown key(s): {', '.join(unknown)}.")
        return super().to_internal_value(data)

    def validate_page(self, value):
        """Reject page 0; negative values address pages from the end."""

        if value == 0:
            raise serializers.ValidationError("Page numbering starts at 1.")
        return value


class ESignInitiateSerializer(serializers.Serializer):
    """Payload of ``POST /esign/_esign/``.

    Checks only the request itself (spec 0015 #6.1). The file is looked up by
    initiation, after the entity's authorizer has allowed the caller, so a
    caller who may not sign the entity learns nothing about ``file_id``
    (Access, ES-11).
    """

    organization_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    module = serializers.CharField(max_length=64)
    # Both required: an entity type decides who may sign (Access, ES-2).
    entity_type = serializers.ChoiceField(choices=EntityType.choices)
    entity_id = serializers.CharField(max_length=64)
    file_id = serializers.CharField(max_length=64)
    signing_method = serializers.CharField(
        max_length=32, required=False, allow_blank=True, default=""
    )
    sign_placeholder = SignPlaceholderSerializer()


class ESignInitiationResponseSerializer(serializers.Serializer):
    """Body returned by initiation and retry (spec 0015 #6.1, spec 0038 #6.1).

    ``payload`` is opaque to the client: it is posted verbatim to ``action_url``
    so no provider knowledge leaks into the UI. ``completion`` tells the browser
    what to do next — ``CALLBACK`` means redirect to the ESP and await the
    callback; ``CLIENT_SIGNATURE`` means call the local agent then ``_complete``.
    ``esign_url``/``form_fields`` are kept as aliases of ``action_url``/``payload``
    for one release.
    """

    transaction_id = serializers.UUIDField()
    provider_transaction_id = serializers.CharField()
    completion = serializers.CharField()
    expires_at = serializers.DateTimeField()
    action_url = serializers.URLField()
    esign_url = serializers.URLField()
    form_method = serializers.CharField()
    payload = serializers.DictField(child=serializers.CharField())
    form_fields = serializers.DictField(child=serializers.CharField())


class ClientSignatureCompleteSerializer(serializers.Serializer):
    """Payload of ``POST /esign/transactions/{id}/_complete`` (spec 0038 #6.3).

    The certificate metadata is never taken from the request; the server reads it
    from the verified CMS, so a client cannot mislabel it.
    """

    # Blank is allowed through so the service reports the domain's
    # ``ESIGN_CLIENT_SIGNATURE_MISSING`` rather than a generic field error.
    pkcs7 = serializers.CharField(trim_whitespace=False, allow_blank=True)


class ESignTransactionSerializer(serializers.ModelSerializer):
    """Status of a signing transaction (spec 0015 #6.2)."""

    transaction_id = serializers.UUIDField(source="id", read_only=True)
    # What the signer may do next, from the checks the endpoints make (Access, ES-7).
    allowed_actions = serializers.SerializerMethodField()

    class Meta:
        """Meta options."""

        model = ESignTransaction
        fields = (
            "transaction_id",
            "organization_id",
            "module",
            "entity_type",
            "entity_id",
            "provider",
            "provider_transaction_id",
            "source_file_id",
            "signed_file_id",
            "status",
            "attempt_count",
            "retry_of",
            "failure_code",
            "failure_message",
            "expires_at",
            "callback_received_at",
            "completed_at",
            "created_at",
            "allowed_actions",
        )
        read_only_fields = fields

    def get_allowed_actions(self, transaction) -> list[str]:
        """``retry`` and/or ``complete``, when the endpoint would allow them."""

        return allowed_actions(transaction)
