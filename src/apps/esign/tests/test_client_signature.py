"""Client-signature completion: state gate, decoding and failure paths (spec 0038 #6.3, #8).

Complements ``test_dsc_completion`` (the happy path and capability separation)
with the transitions and guards of ``complete_with_client_signature`` and the
``_complete`` / ``methods`` endpoints.
"""

import base64
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from addon.dsc_esign.tests.factories import detached_cms, make_signer
from apps.esign import errors
from apps.esign.constants import ESIGN_CLIENT_SIGNATURE_INVALID, ESignStatus
from apps.esign.exceptions import (
    ESignClientSignatureInvalid,
    ESignClientSignatureMissing,
    ESignFileStorageError,
    ESignPDFEmbedError,
)
from apps.esign.services.client_signature import _decode
from apps.esign.views import ClientSignatureCompleteView

from .base import ESignTestCase, registered_user

PROVIDERS = {
    "mock": "apps.esign.providers.mock.MockESignProvider",
    "dsc": "addon.dsc_esign.provider.DSCESignProvider",
}


class DecodeTests(ESignTestCase):
    """The base64 envelope is validated before the row is touched."""

    def test_blank_is_missing(self):
        for value in ("", "   ", "\n"):
            with self.assertRaises(ESignClientSignatureMissing):
                _decode(value)

    def test_non_base64_is_invalid(self):
        with self.assertRaises(ESignClientSignatureInvalid):
            _decode("@@not base64@@")

    def test_padding_only_is_invalid(self):
        with self.assertRaises(ESignClientSignatureInvalid):
            _decode("====")

    def test_line_wrapped_base64_is_accepted(self):
        raw = bytes(range(200))
        encoded = base64.b64encode(raw).decode()
        wrapped = "\r\n".join(encoded[i : i + 64] for i in range(0, len(encoded), 64))
        self.assertEqual(_decode(wrapped), raw)


@override_settings(
    ESIGN_PROVIDERS=PROVIDERS,
    ESIGN_DEFAULT_PROVIDER="mock",
    DSC_ESIGN_AGENT_URL="http://localhost:1620/sign",
    DSC_ESIGN_ALLOW_UNTRUSTED_CERT=True,
    DSC_ESIGN_TRUST_ROOTS="",
    PDF_SIGNATURE_HASH_ALGORITHM="SHA256",
)
class CompleteEndpointTests(ESignTestCase):
    """``POST /esign/transactions/{id}/_complete/`` beyond the happy path."""

    def setUp(self):
        super().setUp()
        self.signer = make_signer()

    def _pkcs7(self, transaction):
        digest = bytes.fromhex(transaction.document_hash)
        return base64.b64encode(detached_cms(self.signer, digest).dump()).decode()

    def _complete(self, transaction, pkcs7=None, **extra):
        body = {"pkcs7": self._pkcs7(transaction) if pkcs7 is None else pkcs7}
        return self.client.post(
            reverse("esign-complete", args=[transaction.pk]), body, format="json", **extra
        )

    # -- state gate ---------------------------------------------------------
    def test_completing_twice_is_idempotent(self):
        transaction = self.create_transaction(provider="dsc")
        first = self._complete(transaction)
        self.assertEqual(first.status_code, status.HTTP_200_OK)

        second = self._complete(transaction)
        self.assertEqual(second.status_code, status.HTTP_200_OK)
        self.assertEqual(second.json()["signed_file_id"], first.json()["signed_file_id"])
        # Embedded once: the replay does not re-sign.
        self.assertEqual(len(self.pdf.embed_calls), 1)

    def test_a_row_already_signing_is_refused(self):
        transaction = self.create_transaction(provider="dsc", status=ESignStatus.SIGNING.value)
        self.assert_error(self._complete(transaction), errors.ALREADY_IN_PROGRESS)
        self.assertEqual(self.pdf.embed_calls, [])

    def test_failed_and_expired_rows_are_not_processable(self):
        for terminal in (ESignStatus.FAILURE.value, ESignStatus.EXPIRED.value):
            with self.subTest(status=terminal):
                transaction = self.create_transaction(provider="dsc", status=terminal)
                self.assert_error(self._complete(transaction), errors.TRANSACTION_NOT_PROCESSABLE)

    def test_late_completion_expires_the_row(self):
        transaction = self.create_transaction(
            provider="dsc", expires_at=timezone.now() - timedelta(days=1)
        )
        self.assert_error(self._complete(transaction), errors.RESPONSE_STALE)
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, ESignStatus.EXPIRED.value)
        self.assertEqual(self.pdf.embed_calls, [])

    def test_within_grace_period_is_still_accepted(self):
        transaction = self.create_transaction(
            provider="dsc", expires_at=timezone.now() - timedelta(seconds=5)
        )
        self.assertEqual(self._complete(transaction).status_code, status.HTTP_200_OK)

    # -- scoping and request validation ------------------------------------
    def test_another_users_transaction_is_not_found(self):
        transaction = self.create_transaction(provider="dsc")
        self.client.force_authenticate(user=registered_user(mobile_number="+919800000001"))
        response = self._complete(transaction)
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, ESignStatus.PENDING.value)

    def test_missing_pkcs7_field_is_a_validation_error(self):
        transaction = self.create_transaction(provider="dsc")
        response = self.client.post(
            reverse("esign-complete", args=[transaction.pk]), {}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.json()["errors"][0]["field"], "pkcs7")

    def test_invalid_base64_does_not_touch_the_row(self):
        transaction = self.create_transaction(provider="dsc")
        self.assert_error(self._complete(transaction, "!!!"), errors.CLIENT_SIGNATURE_INVALID)
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, ESignStatus.PENDING.value)

    @override_settings(ESIGN_MAX_CLIENT_SIGNATURE_BYTES=64)
    def test_oversized_body_is_rejected_with_413(self):
        transaction = self.create_transaction(provider="dsc")
        response = self._complete(transaction)
        self.assertEqual(response.status_code, status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, ESignStatus.PENDING.value)

    @override_settings(ESIGN_MAX_CLIENT_SIGNATURE_BYTES=0)
    def test_zero_limit_disables_the_size_check(self):
        transaction = self.create_transaction(provider="dsc")
        self.assertEqual(self._complete(transaction).status_code, status.HTTP_200_OK)

    def test_malformed_content_length_is_ignored(self):
        request = SimpleNamespace(META={"CONTENT_LENGTH": "abc"})
        self.assertIsNone(ClientSignatureCompleteView()._reject_oversized(request))

    # -- verification and finalize failures ---------------------------------
    def test_untrusted_certificate_is_forbidden_and_recorded(self):
        transaction = self.create_transaction(provider="dsc")
        with override_settings(DSC_ESIGN_ALLOW_UNTRUSTED_CERT=False):
            response = self._complete(transaction)
        self.assert_error(response, errors.CERTIFICATE_NOT_PERMITTED)
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, ESignStatus.FAILURE.value)
        self.assertEqual(transaction.failure_code, "ESIGN_CERTIFICATE_NOT_PERMITTED")

    def test_provider_bug_records_invalid_signature(self):
        transaction = self.create_transaction(provider="dsc")
        target = "addon.dsc_esign.provider.DSCESignProvider.verify_client_signature"
        with patch(target, side_effect=KeyError("boom")):
            self._complete(transaction)
        transaction.refresh_from_db()
        self.assertEqual(transaction.failure_code, ESIGN_CLIENT_SIGNATURE_INVALID)
        self.assertNotIn("boom", transaction.failure_message)

    def test_embed_failure_after_verification_fails_the_row(self):
        transaction = self.create_transaction(provider="dsc")
        self.pdf.fail_embed = ESignPDFEmbedError()
        self.assert_error(self._complete(transaction), errors.PDF_EMBED_FAILED)
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, ESignStatus.FAILURE.value)
        # The verified certificate metadata is kept for support.
        self.assertIn("certificate_fingerprint", transaction.response_audit)

    def test_upload_failure_after_verification_fails_the_row(self):
        transaction = self.create_transaction(provider="dsc")
        self.files.fail_upload = ESignFileStorageError()
        self.assert_error(self._complete(transaction), errors.SIGNED_UPLOAD_FAILED)
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, ESignStatus.FAILURE.value)

    def test_success_audit_carries_no_signature_bytes(self):
        transaction = self.create_transaction(provider="dsc")
        pkcs7 = self._pkcs7(transaction)
        self._complete(transaction, pkcs7)
        transaction.refresh_from_db()
        self.assertEqual(transaction.response_audit["provider"], "dsc")
        self.assertNotIn(pkcs7[:40], str(transaction.response_audit))

    def test_unregistered_provider_on_the_row_is_a_configuration_error(self):
        transaction = self.create_transaction(provider="gone")
        response = self._complete(transaction)
        self.assert_error(response, errors.PROVIDER_NOT_CONFIGURED)


@override_settings(ESIGN_PROVIDERS=PROVIDERS, ESIGN_DEFAULT_PROVIDER="mock")
class MethodsEndpointTests(ESignTestCase):
    """``GET /esign/methods/`` honours the allow-list and skips broken entries."""

    def _methods(self):
        return [m["method"] for m in self.client.get(reverse("esign-methods")).json()["methods"]]

    @override_settings(ESIGN_ENABLED_METHODS=["dsc"])
    def test_allow_list_narrows_the_methods(self):
        self.assertEqual(self._methods(), ["dsc"])

    @override_settings(
        ESIGN_PROVIDERS={**PROVIDERS, "broken": "apps.esign.providers.nope.Missing"},
    )
    def test_unresolvable_provider_is_hidden(self):
        self.assertEqual(sorted(self._methods()), ["dsc", "mock"])

    def test_requires_authentication(self):
        self.client.force_authenticate(user=None)
        response = self.client.get(reverse("esign-methods"))
        self.assertIn(
            response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
        )


@override_settings(ESIGN_PROVIDERS=PROVIDERS, ESIGN_DEFAULT_PROVIDER="mock")
class InitiationRoutingTests(ESignTestCase):
    """Initiation chooses the provider; later steps follow the row."""

    def test_default_provider_is_used_without_a_method(self):
        response = self.initiate()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        body = response.json()
        self.assertEqual(body["completion"], "CALLBACK")
        # Provider-agnostic names and their deprecated aliases agree.
        self.assertEqual(body["action_url"], body["esign_url"])
        self.assertEqual(body["payload"], body["form_fields"])

    def test_unknown_method_is_not_enabled(self):
        self.assert_error(self.initiate(signing_method="nope"), errors.METHOD_NOT_ENABLED)

    @override_settings(DSC_ESIGN_AGENT_URL="http://localhost:1620/sign")
    def test_retry_stays_with_the_attempts_own_provider(self):
        failed = self.create_transaction(provider="dsc")
        failed.mark_failed("ESIGN_CLIENT_SIGNATURE_INVALID", "bad")

        response = self.client.post(reverse("esign-retry", args=[failed.pk]))
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        body = response.json()
        self.assertEqual(body["completion"], "CLIENT_SIGNATURE")
        self.assertEqual(body["action_url"], "http://localhost:1620/sign")
