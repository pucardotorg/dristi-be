"""Access to the eSign endpoints (spec 0015 Access, ES-9; spec 0040 #10).

The matrix covers the rows this module owns: signing methods, the caller's own
transaction (status, retry, complete), the ESP callback and "sign anything
else". The rows for each entity type are their owners' to test, through a
direct ``POST esign/_esign/``, in the owner's own access tests. The rule tests
pin the authorizer contract with stub authorizers.
"""

from datetime import timedelta

from django.core.checks import Error
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound

from apps.api import errors as api_errors
from apps.esign import checks, errors, permissions
from apps.esign.constants import ENTITY_TYPE_OWNERS, EntityType, ESignStatus
from apps.esign.models import ESignTransaction
from apps.esign.services.actions import COMPLETE, RETRY
from apps.users.models import AdvocateProfile, ApprovalStatus, Role
from apps.users.services.permissions import IsNotAwaitingApproval

from .base import ESignTestCase, allow_entity_type, registered_user

NO_AUTHORIZER = (
    EntityType.JUDGEMENT.value,
    EntityType.VAKALATNAMA.value,
    EntityType.SUMMONS.value,
    EntityType.WARRANT.value,
    EntityType.NOTICE.value,
)
PROFILES = (
    Role.LITIGANT.value,
    Role.POWER_OF_ATTORNEY.value,
)
PROVIDERS = {
    "mock": "apps.esign.providers.mock.MockESignProvider",
    "dsc": "addon.dsc_esign.provider.DSCESignProvider",
}


def refuse(*, file_id=None, **kwargs):
    """An authorizer for a caller who sees the entity but may not sign it."""

    return False


def hide(*, file_id=None, **kwargs):
    """An authorizer for a caller who cannot see the entity."""

    raise NotFound("Not found.")


class AccessMatrixTests(ESignTestCase):
    """Each row this module owns, for every caller (Access table)."""

    def setUp(self):
        super().setUp()
        self.other = registered_user(mobile_number="+919811111111")

    def as_user(self, user):
        self.client.force_authenticate(user=user)

    def test_any_user_reads_the_signing_methods(self):
        for index, role in enumerate(PROFILES):
            with self.subTest(role=role):
                self.as_user(registered_user(mobile_number=f"+91970000000{index}", role=role))
                response = self.client.get(reverse("esign-methods"))
                self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_own_transaction_is_readable_and_another_users_is_not(self):
        transaction = self.create_transaction()
        url = reverse("esign-transaction", args=[transaction.pk])

        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)

        self.as_user(self.other)
        self.assert_error(self.client.get(url), api_errors.NOT_FOUND)

    def test_own_transaction_is_retried_and_another_users_is_not_found(self):
        transaction = self.create_transaction(status=ESignStatus.FAILURE.value)
        url = reverse("esign-retry", args=[transaction.pk])

        self.as_user(self.other)
        self.assert_error(self.client.post(url), api_errors.NOT_FOUND)

        self.as_user(self.user)
        self.assertEqual(self.client.post(url).status_code, status.HTTP_201_CREATED)

    @override_settings(
        ESIGN_PROVIDERS=PROVIDERS,
        ESIGN_DEFAULT_PROVIDER="mock",
        DSC_ESIGN_AGENT_URL="http://localhost:1620/sign",
    )
    def test_another_users_transaction_cannot_be_completed(self):
        transaction = self.create_transaction(provider="dsc")

        self.as_user(self.other)
        response = self.client.post(
            reverse("esign-complete", args=[transaction.pk]), {"pkcs7": "AAAA"}, format="json"
        )

        self.assert_error(response, api_errors.NOT_FOUND)
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, ESignStatus.PENDING.value)

    def test_the_callback_is_the_only_gate_opt_out(self):
        transaction = self.create_transaction()
        self.client.force_authenticate(user=None)

        response = self.post_callback(transaction)

        self.assertIn(response.status_code, (status.HTTP_200_OK, status.HTTP_302_FOUND))
        transaction.refresh_from_db()
        self.assertEqual(transaction.status, ESignStatus.SUCCESS.value)

    def test_json_endpoints_refuse_anonymous_callers(self):
        transaction = self.create_transaction()
        self.client.force_authenticate(user=None)
        for method, url in (
            ("post", reverse("esign-initiate")),
            ("get", reverse("esign-transaction", args=[transaction.pk])),
            ("post", reverse("esign-retry", args=[transaction.pk])),
            ("post", reverse("esign-complete", args=[transaction.pk])),
            ("get", reverse("esign-methods")),
        ):
            with self.subTest(url=url):
                response = getattr(self.client, method)(url, {}, format="json")
                # SessionAuthentication sets no WWW-Authenticate header, so DRF
                # reports a missing credential as 403 (not 401), with E00102.
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
                self.assertEqual(
                    response.json()["errors"][0]["code"], api_errors.NOT_AUTHENTICATED.code
                )

    def test_entity_types_without_an_authorizer_are_signed_by_nobody(self):
        """Fail closed (spec 0040 A-9): JUDGEMENT, VAKALATNAMA and the processes' types."""
        for entity_type in NO_AUTHORIZER:
            with self.subTest(entity_type=entity_type):
                self.assertIsNone(permissions.resolve_authorizer(entity_type))
                self.assert_error(self.initiate(entity_type=entity_type), errors.NOT_PERMITTED)
        permissions.unregister_entity_authorizer(EntityType.OTHER.value)
        self.assert_error(self.initiate(), errors.NOT_PERMITTED)
        self.assertEqual(ESignTransaction.objects.count(), 0)
        self.assertEqual(self.files.uploads, [])


class DefaultGateTests(ESignTestCase):
    """The JSON endpoints run every default gate (spec 0040 #2; Access, ES-1)."""

    def test_an_advocate_awaiting_approval_is_refused_at_gate_three(self):
        advocate = registered_user(mobile_number="+919822222222", role=Role.ADVOCATE.value)
        AdvocateProfile.objects.create(
            user=advocate,
            bar_registration_id="KL/123/2020",
            approval_status=ApprovalStatus.PENDING,
        )
        self.client.force_authenticate(user=advocate)

        response = self.initiate()

        # IsNotAwaitingApproval carries no code of its own: the generic 403.
        self.assert_error(response, api_errors.PERMISSION_DENIED)
        self.assertEqual(response.json()["errors"][0]["message"], IsNotAwaitingApproval.message)
        self.assertEqual(ESignTransaction.objects.count(), 0)

    def test_a_user_who_owes_the_current_terms_is_refused(self):
        self.user.terms_version_accepted = 0
        self.user.save(update_fields=["terms_version_accepted"])

        for response in (
            self.initiate(),
            self.client.get(reverse("esign-methods")),
        ):
            with self.subTest(path=response.request["PATH_INFO"]):
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
                self.assertEqual(response.json()["errors"][0]["code"], "E01007")


class AuthorizerRuleTests(ESignTestCase):
    """The authorizer contract, with a stub for each outcome (Access, ES-3)."""

    def test_allowed(self):
        response = self.initiate()
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_refused_is_forbidden(self):
        allow_entity_type(self, "OTHER", refuse)
        self.assert_error(self.initiate(), errors.NOT_PERMITTED)

    def test_hidden_is_not_found(self):
        allow_entity_type(self, "OTHER", hide)
        self.assert_error(self.initiate(), api_errors.NOT_FOUND)
        self.assertEqual(ESignTransaction.objects.count(), 0)

    def test_an_authorizer_without_file_id_is_rejected_at_registration(self):
        def blind(*, user, entity_type, entity_id, organization_id=None):
            return True

        with self.assertRaises(TypeError):
            permissions.register_entity_authorizer("OTHER", blind)
        with self.assertRaises(TypeError):
            permissions.register_entity_authorizer("OTHER", max)
        with self.assertRaises(TypeError):
            permissions.register_entity_authorizer("OTHER", "not callable")

    def test_the_authorizer_is_given_the_entity_and_the_document(self):
        seen = {}

        def authorizer(**kwargs):
            seen.update(kwargs)
            return True

        allow_entity_type(self, "OTHER", authorizer)
        organization_id = "11111111-1111-1111-1111-111111111111"
        self.initiate(organization_id=organization_id)

        self.assertEqual(seen["user"], self.user)
        self.assertEqual(seen["entity_type"], "OTHER")
        self.assertEqual(seen["entity_id"], "9f2c0001")
        self.assertEqual(str(seen["organization_id"]), organization_id)
        self.assertEqual(seen["file_id"], self.source_file_id)

    def test_a_lock_that_is_not_callable_is_rejected_at_registration(self):
        with self.assertRaises(TypeError):
            permissions.register_entity_authorizer("OTHER", refuse, lock="not callable")

    def test_unregistering_drops_the_lock(self):
        allow_entity_type(self, "OTHER", lock=lambda *, entity_id: None)
        permissions.unregister_entity_authorizer("OTHER")

        self.assertIsNone(permissions.resolve_lock("OTHER"))

    def test_the_authorizer_is_asked_again_with_the_entity_locked(self):
        """Once before any PDF work, and again just before the attempt is created."""
        events = []

        def authorizer(**kwargs):
            events.append("authorize")
            return True

        def prepare(*args, **kwargs):
            events.append("prepare")
            return prepare_for_signing(*args, **kwargs)

        prepare_for_signing = self.pdf.prepare_for_signing
        self.pdf.prepare_for_signing = prepare
        allow_entity_type(
            self, "OTHER", authorizer, lock=lambda *, entity_id: events.append(f"lock {entity_id}")
        )

        response = self.initiate()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(events, ["authorize", "prepare", "lock 9f2c0001", "authorize"])

    def test_a_refusal_once_locked_creates_nothing_and_deletes_the_copy(self):
        """The entity left signing while the document was prepared."""
        answers = iter((True, False))
        allow_entity_type(self, "OTHER", lambda **kwargs: next(answers))

        self.assert_error(self.initiate(), errors.NOT_PERMITTED)

        self.assertEqual(ESignTransaction.objects.count(), 0)
        self.assertEqual(len(self.files.uploads), 1)
        self.assertEqual(self.files.deleted, [self.files.uploads[0]["id"]])

    def test_retry_asks_again_with_the_entity_locked(self):
        transaction = self.create_transaction(status=ESignStatus.FAILURE.value)
        events = []

        def authorizer(**kwargs):
            events.append("authorize")
            return True

        allow_entity_type(
            self, "OTHER", authorizer, lock=lambda *, entity_id: events.append(f"lock {entity_id}")
        )

        response = self.client.post(reverse("esign-retry", args=[transaction.pk]))

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.json())
        self.assertEqual(events, ["authorize", "lock 9f2c0001", "authorize"])

    def test_entity_type_and_entity_id_are_required(self):
        for overrides, field in (
            ({"entity_type": ""}, "entity_type"),
            ({"entity_id": ""}, "entity_id"),
        ):
            with self.subTest(field=field):
                response = self.initiate(**overrides)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(response.json()["errors"][0]["field"], field)
        for field in ("entity_type", "entity_id"):
            with self.subTest(missing=field):
                payload = self.initiate_payload()
                del payload[field]
                response = self.client.post(reverse("esign-initiate"), payload, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(response.json()["errors"][0]["field"], field)

    def test_retry_asks_the_authorizer_again(self):
        transaction = self.create_transaction(status=ESignStatus.FAILURE.value)
        url = reverse("esign-retry", args=[transaction.pk])

        allow_entity_type(self, "OTHER", refuse)
        self.assert_error(self.client.post(url), errors.NOT_PERMITTED)

        allow_entity_type(self, "OTHER", hide)
        self.assert_error(self.client.post(url), api_errors.NOT_FOUND)

        self.assertEqual(ESignTransaction.objects.count(), 1)

    def test_no_staff_bypass(self):
        self.user.is_staff = True
        self.user.is_superuser = True
        self.user.save(update_fields=["is_staff", "is_superuser"])
        allow_entity_type(self, "OTHER", refuse)

        self.assert_error(self.initiate(), errors.NOT_PERMITTED)

        other = self.create_transaction(signer=registered_user(mobile_number="+919833333333"))
        response = self.client.get(reverse("esign-transaction", args=[other.pk]))
        self.assert_error(response, api_errors.NOT_FOUND)


class FileChecksAfterAuthorizerTests(ESignTestCase):
    """A caller the authorizer refuses learns nothing about ``file_id`` (Access, ES-11)."""

    def setUp(self):
        super().setUp()
        self.missing = "does-not-exist"
        self.not_pdf = self.files.add(b"plain text", content_type="text/plain")

    def file_ids(self):
        return {"missing": self.missing, "not a PDF": self.not_pdf, "PDF": self.source_file_id}

    def test_a_refused_caller_gets_forbidden_for_every_file(self):
        allow_entity_type(self, "OTHER", refuse)
        for name, file_id in self.file_ids().items():
            with self.subTest(file=name):
                self.assert_error(self.initiate(file_id=file_id), errors.NOT_PERMITTED)

    def test_a_hidden_entity_is_not_found_for_every_file(self):
        allow_entity_type(self, "OTHER", hide)
        for name, file_id in self.file_ids().items():
            with self.subTest(file=name):
                self.assert_error(self.initiate(file_id=file_id), api_errors.NOT_FOUND)

    def test_the_file_is_not_read_before_the_authorizer_allows(self):
        reads = []
        get_metadata = self.files.get_metadata

        def counting(file_id):
            reads.append(file_id)
            return get_metadata(file_id)

        self.files.get_metadata = counting
        allow_entity_type(self, "OTHER", refuse)

        self.initiate(file_id=self.not_pdf)

        self.assertEqual(reads, [])
        self.assertEqual(self.files.content_reads, [])

    def test_an_allowed_caller_gets_the_file_errors(self):
        self.assert_error(
            self.initiate(file_id=self.missing), api_errors.DOES_NOT_EXIST, field="file_id"
        )
        self.assert_error(self.initiate(file_id=self.not_pdf), errors.NOT_A_PDF, field="file_id")


class SignerNameTests(ESignTestCase):
    """The visible signer is the account's, never the request's (Access, ES-10)."""

    def placeholder(self, **overrides):
        return {**self.initiate_payload()["sign_placeholder"], **overrides}

    def test_another_signer_name_is_replaced_by_the_signers_own(self):
        response = self.initiate(sign_placeholder=self.placeholder(signer_name="Someone Else"))

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        [prepared] = self.pdf.prepare_calls
        self.assertEqual(prepared["signer_name"], self.user.name)
        transaction = ESignTransaction.objects.get()
        self.assertEqual(transaction.sign_placeholder["signer_name"], self.user.name)

    def test_an_account_without_a_name_leaves_the_line_out(self):
        self.user.name = ""
        self.user.save(update_fields=["name"])

        self.initiate(sign_placeholder=self.placeholder(signer_name="Someone Else"))

        [prepared] = self.pdf.prepare_calls
        self.assertNotIn("signer_name", prepared)

    def test_in_process_callers_keep_their_own_value(self):
        from apps.esign.services import initiate_esign

        initiate_esign(
            user=self.user,
            module="orders",
            file_id=self.source_file_id,
            entity_type="OTHER",
            entity_id="9f2c0001",
            sign_placeholder=self.placeholder(signer_name="Judicial Magistrate"),
        )

        [prepared] = self.pdf.prepare_calls
        self.assertEqual(prepared["signer_name"], "Judicial Magistrate")


class AllowedActionsTests(ESignTestCase):
    """``allowed_actions`` offers only what the endpoint would allow (Access, ES-7)."""

    def status_of(self, transaction):
        response = self.client.get(reverse("esign-transaction", args=[transaction.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.json()["allowed_actions"]

    def test_a_failed_row_offers_retry_until_a_fresh_attempt_is_live(self):
        failed = self.create_transaction(status=ESignStatus.FAILURE.value)
        self.assertEqual(self.status_of(failed), [RETRY])

        fresh = self.create_transaction(provider_transaction_id="orders-fresh")
        self.assertEqual(fresh.status, ESignStatus.PENDING.value)

        self.assertEqual(self.status_of(failed), [])
        response = self.client.post(reverse("esign-retry", args=[failed.pk]))
        self.assert_error(response, errors.ALREADY_IN_PROGRESS)

    def test_no_retry_when_the_authorizer_refuses(self):
        failed = self.create_transaction(status=ESignStatus.EXPIRED.value)
        for authorizer in (refuse, hide):
            with self.subTest(authorizer=authorizer.__name__):
                allow_entity_type(self, "OTHER", authorizer)
                self.assertEqual(self.status_of(failed), [])

    def test_no_retry_once_retried_or_out_of_attempts(self):
        retried = self.create_transaction(status=ESignStatus.FAILURE.value)
        self.create_transaction(
            status=ESignStatus.FAILURE.value,
            provider_transaction_id="orders-child",
            retry_of=retried,
            attempt_count=2,
        )
        self.assertEqual(self.status_of(retried), [])

        with self.settings(ESIGN_MAX_ATTEMPTS=1):
            exhausted = self.create_transaction(
                status=ESignStatus.FAILURE.value, provider_transaction_id="orders-last"
            )
            self.assertEqual(self.status_of(exhausted), [])

    def test_no_retry_while_esign_is_disabled(self):
        failed = self.create_transaction(status=ESignStatus.FAILURE.value)

        with self.settings(ESIGN_ENABLED=False):
            self.assertEqual(self.status_of(failed), [])
            response = self.client.post(reverse("esign-retry", args=[failed.pk]))
        self.assert_error(response, errors.DISABLED)

    def test_no_retry_when_the_rows_provider_is_no_longer_registered(self):
        failed = self.create_transaction(status=ESignStatus.FAILURE.value, provider="gone")

        self.assertEqual(self.status_of(failed), [])
        response = self.client.post(reverse("esign-retry", args=[failed.pk]))
        self.assert_error(response, errors.PROVIDER_NOT_CONFIGURED)

    def test_live_and_successful_rows_offer_nothing_on_a_callback_provider(self):
        for row_status in (ESignStatus.PENDING.value, ESignStatus.SUCCESS.value):
            with self.subTest(status=row_status):
                ESignTransaction.objects.all().delete()
                transaction = self.create_transaction(status=row_status, signed_file_id="s-1")
                self.assertEqual(self.status_of(transaction), [])

    @override_settings(
        ESIGN_PROVIDERS=PROVIDERS,
        ESIGN_DEFAULT_PROVIDER="mock",
        DSC_ESIGN_AGENT_URL="http://localhost:1620/sign",
    )
    def test_a_pending_client_signature_row_offers_complete(self):
        transaction = self.create_transaction(provider="dsc")
        self.assertEqual(self.status_of(transaction), [COMPLETE])

        # Past its window, _complete would only expire it.
        transaction.expires_at = timezone.now() - timedelta(days=1)
        transaction.save(update_fields=["expires_at"])
        self.assertEqual(self.status_of(transaction), [])


class RetryPlaceholderTests(ESignTestCase):
    """A retry whose placeholder is gone re-prepares it (spec 0015 #9)."""

    def test_placeholder_gone_and_source_present_is_re_prepared(self):
        failed = self.create_transaction(status=ESignStatus.FAILURE.value)
        del self.files.storage[failed.placeholder_file_id]

        response = self.client.post(reverse("esign-retry", args=[failed.pk]))

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        retried = ESignTransaction.objects.get(pk=response.json()["transaction_id"])
        self.assertNotEqual(retried.placeholder_file_id, failed.placeholder_file_id)
        self.assertIn(retried.placeholder_file_id, self.files.storage)

    def test_placeholder_and_source_gone_is_placeholder_missing(self):
        failed = self.create_transaction(status=ESignStatus.FAILURE.value)
        del self.files.storage[failed.placeholder_file_id]
        del self.files.storage[self.source_file_id]

        response = self.client.post(reverse("esign-retry", args=[failed.pk]))

        self.assert_error(response, errors.PLACEHOLDER_MISSING)
        claimed = ESignTransaction.objects.get(retry_of=failed)
        self.assertEqual(claimed.status, ESignStatus.FAILURE.value)


class EntityAuthorizerCheckTests(ESignTestCase):
    """``esign.E009``: an installed owner registered no authorizer (Access, ES-5)."""

    def ids(self):
        return [m.id for m in checks._check_entity_authorizers()]

    def test_every_installed_owner_registered_its_authorizer(self):
        self.assertEqual(self.ids(), [])
        self.assertEqual(
            set(ENTITY_TYPE_OWNERS),
            {EntityType.CASE_FILING.value, EntityType.ORDER.value, EntityType.APPLICATION.value},
        )

    def test_a_missing_authorizer_is_an_error(self):
        previous = permissions.resolve_authorizer(EntityType.ORDER.value)
        permissions.unregister_entity_authorizer(EntityType.ORDER.value)
        self.addCleanup(permissions.register_entity_authorizer, EntityType.ORDER.value, previous)

        [message] = checks._check_entity_authorizers()

        self.assertIsInstance(message, Error)
        self.assertEqual(message.id, "esign.E009")
        self.assertIn("ORDER", message.msg)

    def test_types_without_an_owner_are_not_reported(self):
        for entity_type in (*NO_AUTHORIZER, EntityType.OTHER.value):
            self.assertNotIn(entity_type, ENTITY_TYPE_OWNERS)
