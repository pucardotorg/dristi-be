"""Initiation service tests (spec 0015 #2, #9, #14)."""

from datetime import timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from apps.esign import permissions
from apps.esign.checks import check_esign_settings
from apps.esign.constants import (
    ACTIVE_STATUSES,
    ESIGN_FILE_STORAGE_REJECTED,
    ESIGN_FILE_STORAGE_UNAVAILABLE,
    ESIGN_PDF_PREPARATION_FAILED,
    ESIGN_REQUEST_BUILD_FAILED,
    ESIGN_SUPERSEDED,
    ESignStatus,
)
from apps.esign.exceptions import (
    ESignAlreadyInProgress,
    ESignDisabled,
    ESignFileStorageError,
    ESignFileStorageRejected,
    ESignInvalidPlaceholder,
    ESignNotAPDF,
    ESignNotPermitted,
    ESignNotProcessable,
    ESignPDFError,
    ESignRequestBuildFailed,
    ESignSourceNotFound,
)
from apps.esign.models import ESignTransaction
from apps.esign.providers.base import ESignInitiation
from apps.esign.services import initiate_esign, process_callback, retry_transaction
from apps.esign.services.initiation import restart_wait

from .base import PLACEHOLDER, SOURCE_PDF, ESignTestCase, registered_user
from .fakes import PREPARED_MARKER


class InitiationTests(ESignTestCase):
    """The happy path and every failure mode of initiation."""

    def initiate_service(self, **overrides):
        """Call the service directly with the standard arguments."""

        kwargs = {
            "user": self.user,
            "module": "orders",
            "file_id": self.source_file_id,
            "entity_type": "OTHER",
            "entity_id": "9f2c0001",
            "organization_id": None,
            "sign_placeholder": dict(PLACEHOLDER),
        }
        kwargs.update(overrides)
        return initiate_esign(**kwargs)

    def test_happy_path_creates_a_pending_transaction(self):
        """The document is prepared, stored, and a PENDING row is created."""
        result = self.initiate_service()
        transaction = result.transaction

        self.assertEqual(transaction.status, ESignStatus.PENDING.value)
        self.assertEqual(transaction.provider, "mock")
        self.assertEqual(transaction.signer, self.user)
        self.assertEqual(transaction.source_file_id, self.source_file_id)
        self.assertTrue(transaction.placeholder_file_id)
        self.assertEqual(transaction.signature_field_name, "Signature1")
        self.assertTrue(transaction.document_hash)
        self.assertEqual(transaction.sign_placeholder, PLACEHOLDER)
        self.assertGreater(transaction.expires_at, transaction.created_at)
        self.assertEqual(
            result.initiation.provider_transaction_id, transaction.provider_transaction_id
        )

    def test_source_document_is_never_modified(self):
        """The prepared PDF is a new file; the source is byte-identical."""
        result = self.initiate_service()

        self.assertEqual(self.files.content_of(self.source_file_id), SOURCE_PDF)
        self.assertEqual(
            self.files.content_of(result.transaction.placeholder_file_id),
            SOURCE_PDF + PREPARED_MARKER,
        )

    def test_placeholder_is_tagged_for_discovery(self):
        """Artefacts carry the esign, module and entity tags (#4.2)."""
        self.initiate_service()
        upload = self.files.uploads[0]

        self.assertEqual(upload["file_type"], "pdf")
        self.assertEqual(upload["tags"], ["esign", "orders", "9f2c0001"])
        self.assertEqual(upload["user_id"], str(self.user.pk))

    def test_placement_is_passed_through_to_the_pdf_adapter(self):
        """The adapter receives the caller's placement verbatim.

        Narrowing it to the keys 0016 accepts is the adapter's job and is
        covered in ``test_clients``.
        """
        self.initiate_service()
        self.assertEqual(self.pdf.prepare_calls, [PLACEHOLDER])

    @override_settings(ESIGN_ENABLED=False)
    def test_kill_switch_refuses_initiation(self):
        """Nothing is prepared or stored while eSign is off."""
        with self.assertRaises(ESignDisabled):
            self.initiate_service()
        self.assertEqual(ESignTransaction.objects.count(), 0)
        self.assertEqual(self.files.uploads, [])

    def test_missing_source_stores_nothing(self):
        """A failure before the row exists leaves no trace."""
        with self.assertRaises(ESignSourceNotFound):
            self.initiate_service(file_id="does-not-exist")
        self.assertEqual(ESignTransaction.objects.count(), 0)

    def test_non_pdf_source_is_refused(self):
        """Only PDFs can be signed."""
        docx = self.files.add(b"not a pdf", content_type="application/msword")
        with self.assertRaises(ESignNotAPDF):
            self.initiate_service(file_id=docx)
        self.assertEqual(ESignTransaction.objects.count(), 0)

    def test_invalid_placement_is_refused(self):
        """A placement the PDF Service rejects never becomes a transaction."""
        self.pdf.fail_prepare = ESignInvalidPlaceholder()
        with self.assertRaises(ESignInvalidPlaceholder):
            self.initiate_service()
        self.assertEqual(ESignTransaction.objects.count(), 0)

    def test_pdf_service_failure_stores_nothing(self):
        """A preparation failure is reported and nothing is persisted."""
        self.pdf.fail_prepare = ESignPDFError()
        with self.assertRaises(ESignPDFError) as caught:
            self.initiate_service()
        self.assertEqual(caught.exception.code, ESIGN_PDF_PREPARATION_FAILED)
        self.assertEqual(ESignTransaction.objects.count(), 0)

    def test_file_storage_failure_stores_nothing(self):
        """A placeholder upload failure is reported and nothing is persisted."""
        self.files.fail_upload = ESignFileStorageError()
        with self.assertRaises(ESignFileStorageError) as caught:
            self.initiate_service()
        self.assertEqual(caught.exception.code, ESIGN_FILE_STORAGE_UNAVAILABLE)
        self.assertEqual(ESignTransaction.objects.count(), 0)

    def test_file_storage_rejection_is_not_reported_as_an_outage(self):
        """A refused payload has its own code and keeps storage's reason."""
        self.files.fail_upload = ESignFileStorageRejected(
            "Document storage rejected the request. files[0].file_type: bad value."
        )
        with self.assertRaises(ESignFileStorageRejected) as caught:
            self.initiate_service()
        self.assertEqual(caught.exception.code, ESIGN_FILE_STORAGE_REJECTED)
        self.assertIn("files[0].file_type", caught.exception.message)
        self.assertEqual(ESignTransaction.objects.count(), 0)

    def test_provider_build_failure_leaves_a_failed_transaction(self):
        """Once the row exists, the failure is recorded on it."""
        with patch(
            "apps.esign.providers.mock.MockESignProvider.build_initiation",
            side_effect=RuntimeError("keystore gone"),
        ):
            with self.assertRaises(ESignRequestBuildFailed):
                self.initiate_service()

        transaction = ESignTransaction.objects.get()
        self.assertEqual(transaction.status, ESignStatus.FAILURE.value)
        self.assertEqual(transaction.failure_code, ESIGN_REQUEST_BUILD_FAILED)
        self.assertTrue(transaction.failure_message)
        # The placeholder is kept so a retry does not re-prepare the source.
        self.assertTrue(transaction.placeholder_file_id)
        # Nothing about the provider's internal error travels to the client.
        self.assertNotIn("keystore", transaction.failure_message)

    def test_permission_denial_stores_nothing(self):
        """Whether a user may sign is the owning module's decision."""
        permissions.register_entity_authorizer("OTHER", lambda **kwargs: False)
        self.addCleanup(permissions.unregister_entity_authorizer, "OTHER")

        with self.assertRaises(ESignNotPermitted):
            self.initiate_service()
        self.assertEqual(ESignTransaction.objects.count(), 0)
        self.assertEqual(self.files.uploads, [])

    def test_registered_authorizer_receives_the_entity_context(self):
        """The authorizer is called with the user and the entity it guards."""
        seen = {}

        def authorizer(**kwargs):
            seen.update(kwargs)
            return True

        permissions.register_entity_authorizer("OTHER", authorizer)
        self.addCleanup(permissions.unregister_entity_authorizer, "OTHER")

        self.initiate_service()

        self.assertEqual(seen["user"], self.user)
        self.assertEqual(seen["entity_type"], "OTHER")
        self.assertEqual(seen["entity_id"], "9f2c0001")
        # Only an authorizer that declares it is given the document.
        self.assertNotIn("file_id", seen)

    def test_an_authorizer_asking_for_the_document_receives_it(self):
        """An authorizer with a ``file_id`` parameter is told which file is to be signed."""
        seen = {}

        def authorizer(*, user, entity_type, entity_id, organization_id=None, file_id=None):
            seen["file_id"] = file_id
            return True

        permissions.register_entity_authorizer("OTHER", authorizer)
        self.addCleanup(permissions.unregister_entity_authorizer, "OTHER")

        self.initiate_service()

        self.assertEqual(seen["file_id"], self.source_file_id)

    def test_request_audit_is_persisted_without_secrets(self):
        """Only non-sensitive request metadata is stored."""
        with patch("apps.esign.providers.mock.MockESignProvider.build_initiation") as build:
            build.return_value = type(
                "Initiation",
                (),
                {
                    "esign_url": "https://esp.example/esign",
                    "form_fields": {"eSignRequest": "abc"},
                    "provider_transaction_id": "orders-audit",
                    "request_audit": {
                        "asp_id": "ASP-1",
                        "keystore_password": "hunter2",
                        "signature": "x" * 400,
                        "signature_count": 1,
                    },
                },
            )()
            result = self.initiate_service()

        audit = result.transaction.request_audit
        self.assertEqual(audit["asp_id"], "ASP-1")
        self.assertEqual(audit["signature_count"], 1)
        self.assertNotIn("keystore_password", audit)
        self.assertNotIn("signature", audit)


class DuplicateProviderIdTests(ESignTestCase):
    """A provider that re-issues an existing correlation id."""

    def test_duplicate_provider_transaction_id_fails_the_new_row(self):
        """The unique pair holds, and the new attempt is recorded as failed."""
        first = self.create_transaction(provider_transaction_id="orders-duplicate")

        with patch("apps.esign.providers.mock.MockESignProvider.build_initiation") as build:
            build.return_value = ESignInitiation(
                esign_url="https://esp.example/esign",
                form_fields={"eSignRequest": "abc"},
                provider_transaction_id=first.provider_transaction_id,
                request_audit={},
            )
            with self.assertRaises(ESignRequestBuildFailed):
                initiate_esign(
                    user=self.user,
                    module="orders",
                    file_id=self.source_file_id,
                    sign_placeholder=dict(PLACEHOLDER),
                )

        duplicate = ESignTransaction.objects.exclude(pk=first.pk).get()
        self.assertEqual(duplicate.status, ESignStatus.FAILURE.value)
        self.assertEqual(duplicate.failure_code, ESIGN_REQUEST_BUILD_FAILED)
        self.assertEqual(duplicate.provider_transaction_id, "")


class InProgressGuardTests(ESignTestCase):
    """A fresh initiation is refused while the document is already being signed.

    This is what stops a client bypassing the retry budget by calling ``_esign``
    repeatedly instead of ``_retry`` (spec 0015 #6.4).
    """

    def initiate_service(self, **overrides):
        """Call the service with the standard arguments."""

        kwargs = {
            "user": self.user,
            "module": "orders",
            "file_id": self.source_file_id,
            "entity_type": "OTHER",
            "entity_id": "9f2c0001",
            "organization_id": None,
            "sign_placeholder": dict(PLACEHOLDER),
        }
        kwargs.update(overrides)
        return initiate_esign(**kwargs)

    def test_second_initiation_while_pending_is_refused(self):
        """Another signer's live PENDING attempt blocks a new one, and nothing is stored.

        The signer's own PENDING attempt does not block: see RestartOwnAttemptTests.
        """
        self.initiate_service(user=registered_user("+919812345678"))
        uploads_before = len(self.files.uploads)

        with self.assertRaises(ESignAlreadyInProgress):
            self.initiate_service()

        self.assertEqual(ESignTransaction.objects.count(), 1)
        # No placeholder was prepared or stored for the refused call.
        self.assertEqual(len(self.files.uploads), uploads_before)

    def test_initiation_while_signing_is_refused(self):
        """An attempt mid-callback (SIGNING) also blocks a new one."""
        first = self.create_transaction()
        first.mark_signing()

        with self.assertRaises(ESignAlreadyInProgress):
            self.initiate_service()

    def test_a_new_attempt_is_allowed_once_the_previous_one_is_terminal(self):
        """Abandoning a signing (EXPIRED) or a failure frees the document."""
        for terminal in (
            ESignStatus.EXPIRED.value,
            ESignStatus.FAILURE.value,
            ESignStatus.SUCCESS.value,
        ):
            ESignTransaction.objects.all().delete()
            self.create_transaction(status=terminal, signed_file_id="signed-1")

            # A terminal transaction does not hold the document.
            result = self.initiate_service()
            self.assertEqual(result.transaction.status, ESignStatus.PENDING.value)

    def test_a_different_document_is_not_blocked(self):
        """The guard is scoped to one document, not the whole user."""
        self.create_transaction()
        other_file = self.files.add(SOURCE_PDF)

        result = self.initiate_service(file_id=other_file)
        self.assertEqual(result.transaction.source_file_id, other_file)

    def test_a_different_entity_on_the_same_file_is_not_blocked(self):
        """The same file signed for a different entity is a different document."""
        self.create_transaction()

        result = self.initiate_service(entity_type="JUDGEMENT", entity_id="different")
        self.assertEqual(result.transaction.entity_type, "JUDGEMENT")


@override_settings(ESIGN_RESTART_COOLDOWN_SECONDS=0)
class RestartOwnAttemptTests(ESignTestCase):
    """A signer who abandoned their own PENDING attempt may start again.

    The earlier attempt is failed as ``ESIGN_SUPERSEDED`` so a late callback for
    it is refused. Anyone else, and any SIGNING attempt, still blocks. The
    cooldown is off here; ``RestartCooldownTests`` covers it.
    """

    initiate_service = InProgressGuardTests.initiate_service

    def live(self):
        return ESignTransaction.objects.filter(status__in=ACTIVE_STATUSES)

    def test_the_signers_own_pending_attempt_is_superseded(self):
        first = self.initiate_service().transaction

        second = self.initiate_service().transaction

        first.refresh_from_db()
        self.assertEqual(first.status, ESignStatus.FAILURE.value)
        self.assertEqual(first.failure_code, ESIGN_SUPERSEDED)
        self.assertEqual(second.status, ESignStatus.PENDING.value)
        self.assertEqual(list(self.live()), [second])
        # A fresh attempt, not a retry: it neither links to nor counts against the old one.
        self.assertIsNone(second.retry_of)
        self.assertEqual(second.attempt_count, 1)

    def test_it_can_restart_again_and_again(self):
        attempts = [self.initiate_service().transaction for _ in range(3)]

        self.assertEqual(list(self.live()), [attempts[-1]])
        for old in attempts[:-1]:
            old.refresh_from_db()
            self.assertEqual(old.failure_code, ESIGN_SUPERSEDED)

    def test_another_signers_pending_attempt_still_blocks(self):
        other = self.create_transaction(signer=registered_user("+919812345678"))
        uploads_before = len(self.files.uploads)

        with self.assertRaises(ESignAlreadyInProgress):
            self.initiate_service()

        other.refresh_from_db()
        self.assertEqual(other.status, ESignStatus.PENDING.value)
        self.assertEqual(len(self.files.uploads), uploads_before)

    def test_the_signers_own_signing_attempt_still_blocks(self):
        """Once the ESP has answered, the signature in flight is never thrown away."""
        own = self.create_transaction()
        own.mark_signing()

        with self.assertRaises(ESignAlreadyInProgress):
            self.initiate_service()

        own.refresh_from_db()
        self.assertEqual(own.status, ESignStatus.SIGNING.value)

    def test_an_attempt_with_no_signer_still_blocks(self):
        orphan = self.create_transaction(signer=None)

        with self.assertRaises(ESignAlreadyInProgress):
            self.initiate_service()

        orphan.refresh_from_db()
        self.assertEqual(orphan.status, ESignStatus.PENDING.value)

    def test_a_failed_restart_leaves_the_earlier_attempt_live(self):
        """Superseding waits for the new document, so a PDF failure costs nothing."""
        first = self.initiate_service().transaction
        self.pdf.fail_prepare = ESignPDFError()

        with self.assertRaises(ESignPDFError):
            self.initiate_service()

        first.refresh_from_db()
        self.assertEqual(first.status, ESignStatus.PENDING.value)
        self.assertEqual(list(self.live()), [first])

    def test_it_turns_signing_between_the_check_and_the_lock(self):
        """The callback won the race: the restart is refused and the signature kept."""
        first = self.initiate_service().transaction
        real_prepare = self.pdf.prepare_for_signing

        def answer_meanwhile(*args, **kwargs):
            ESignTransaction.objects.filter(pk=first.pk).update(status=ESignStatus.SIGNING.value)
            return real_prepare(*args, **kwargs)

        with (
            patch.object(self.pdf, "prepare_for_signing", side_effect=answer_meanwhile),
            self.assertRaises(ESignAlreadyInProgress),
        ):
            self.initiate_service()

        first.refresh_from_db()
        self.assertEqual(first.status, ESignStatus.SIGNING.value)
        self.assertEqual(ESignTransaction.objects.count(), 1)

    def test_a_late_callback_for_the_superseded_attempt_is_refused(self):
        first = self.initiate_service().transaction
        second = self.initiate_service().transaction

        with self.assertRaises(ESignNotProcessable):
            process_callback(self.callback_payload(first))

        first.refresh_from_db()
        self.assertEqual(first.signed_file_id, "")
        # The new attempt is unaffected and completes as normal.
        outcome = process_callback(self.callback_payload(second))
        self.assertEqual(outcome.status, ESignStatus.SUCCESS.value)

    def test_a_retry_never_supersedes(self):
        """``_retry`` keeps its own rule: refused while any attempt is live."""
        dead = self.create_transaction(status=ESignStatus.EXPIRED.value)
        self.initiate_service()

        with self.assertRaises(ESignAlreadyInProgress):
            retry_transaction(dead, user=self.user)

    def test_another_document_of_the_signer_is_left_alone(self):
        other_file = self.files.add(SOURCE_PDF)
        elsewhere = self.initiate_service(file_id=other_file).transaction

        self.initiate_service()

        elsewhere.refresh_from_db()
        self.assertEqual(elsewhere.status, ESignStatus.PENDING.value)


@override_settings(ESIGN_RESTART_COOLDOWN_SECONDS=30)
class RestartCooldownTests(ESignTestCase):
    """A signer restarts their own attempt only once it is ESIGN_RESTART_COOLDOWN_SECONDS old."""

    initiate_service = InProgressGuardTests.initiate_service

    def age(self, transaction, seconds):
        """Make ``transaction`` look ``seconds`` old."""
        ESignTransaction.objects.filter(pk=transaction.pk).update(
            created_at=timezone.now() - timedelta(seconds=seconds)
        )

    def test_inside_the_cooldown_the_restart_is_refused_with_the_wait(self):
        first = self.initiate_service().transaction
        self.age(first, 10)
        uploads_before = len(self.files.uploads)

        with self.assertRaises(ESignAlreadyInProgress) as caught:
            self.initiate_service()

        self.assertIn("You can start again in 20 seconds", caught.exception.message)
        first.refresh_from_db()
        self.assertEqual(first.status, ESignStatus.PENDING.value)
        # Refused before any PDF work, like any other in-progress refusal.
        self.assertEqual(len(self.files.uploads), uploads_before)

    def test_once_the_cooldown_has_passed_the_restart_is_allowed(self):
        first = self.initiate_service().transaction
        self.age(first, 30)

        second = self.initiate_service().transaction

        first.refresh_from_db()
        self.assertEqual(first.failure_code, ESIGN_SUPERSEDED)
        self.assertEqual(second.status, ESignStatus.PENDING.value)

    def test_the_cooldown_counts_from_the_latest_restart(self):
        first = self.initiate_service().transaction
        self.age(first, 60)
        self.initiate_service()

        with self.assertRaises(ESignAlreadyInProgress):
            self.initiate_service()

    def test_the_wait_is_rounded_up_to_a_whole_second(self):
        now = timezone.now()
        with override_settings(ESIGN_RESTART_COOLDOWN_SECONDS=30):
            self.assertEqual(restart_wait(now - timedelta(seconds=29.2), now=now), 1)
            self.assertEqual(restart_wait(now - timedelta(seconds=30), now=now), 0)
            self.assertEqual(restart_wait(now - timedelta(seconds=45), now=now), 0)
        with override_settings(ESIGN_RESTART_COOLDOWN_SECONDS=0):
            self.assertEqual(restart_wait(now, now=now), 0)

    def test_another_signer_gets_the_plain_message_with_no_wait(self):
        """The cooldown is the owner's: someone else waits for the attempt to finish."""
        first = self.initiate_service(user=registered_user("+919812345678")).transaction
        self.age(first, 60)

        with self.assertRaises(ESignAlreadyInProgress) as caught:
            self.initiate_service()

        self.assertEqual(caught.exception.message, ESignAlreadyInProgress.default_message)

    def test_the_setting_must_be_a_non_negative_integer(self):
        for value, valid in ((0, True), (30, True), (-1, False), (True, False), ("30", False)):
            with self.subTest(value=value), override_settings(ESIGN_RESTART_COOLDOWN_SECONDS=value):
                ids = {message.id for message in check_esign_settings(None)}
                self.assertEqual("esign.E001.ESIGN_RESTART_COOLDOWN_SECONDS" not in ids, valid, ids)


class CachingExclusionTests(ESignTestCase):
    """Transaction rows must never be served from the ORM cache (spec 0012)."""

    def test_transaction_table_is_excluded_from_cachalot(self):
        """Status is read straight after it is written, under a lock."""
        from django.conf import settings

        self.assertIn(ESignTransaction._meta.db_table, settings.CACHALOT_UNCACHABLE_TABLES)


class AuthorizerSignatureTests(SimpleTestCase):
    """``_accepts`` decides whether an authorizer is given the document."""

    def test_a_callable_without_a_readable_signature_is_not_given_extras(self):
        from apps.esign.permissions import _accepts

        # Builtins like ``max`` have no introspectable signature.
        self.assertFalse(_accepts(max, "file_id"))

    def test_a_catch_all_keyword_is_not_a_declared_parameter(self):
        from apps.esign.permissions import _accepts

        self.assertFalse(_accepts(lambda **kwargs: True, "file_id"))
        self.assertTrue(_accepts(lambda *, file_id=None: True, "file_id"))
