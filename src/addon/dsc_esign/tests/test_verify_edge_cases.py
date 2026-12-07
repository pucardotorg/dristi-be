"""Edge cases of client-signature verification (spec 0038 #8.1).

Complements ``test_verify``: alternative key types and padding, structurally
odd CMS blobs, signer-identifier matching and trust-root loading.
"""

import asyncio
import datetime
import hashlib
import os
import tempfile
import uuid
from types import SimpleNamespace

from asn1crypto import cms, pem
from django.test import SimpleTestCase
from pyhanko.sign.signers.pdf_cms import PdfCMSSignedAttributes

from addon.dsc_esign import verify
from addon.dsc_esign.config import DSCESignConfig
from addon.dsc_esign.verify import verify_client_signature
from apps.esign.exceptions import (
    ESignCertificateNotPermitted,
    ESignClientSignatureInvalid,
)

from .factories import detached_cms, make_signer

DIGEST = hashlib.sha256(b"prepared pdf byterange").digest()


def _txn(document_hash=None, **extra):
    return SimpleNamespace(document_hash=(document_hash or DIGEST.hex()), pk=uuid.uuid4(), **extra)


def _config(**overrides):
    base = {"hash_algorithm": "SHA256", "allow_untrusted_cert": True}
    base.update(overrides)
    return DSCESignConfig(**base)


def _reload(content_info) -> cms.ContentInfo:
    """Round-trip through DER so edits behave like a freshly received blob."""

    return cms.ContentInfo.load(content_info.dump())


class AlgorithmTests(SimpleTestCase):
    """Every key type and digest a DSC token may use verifies correctly."""

    def test_ecdsa_signature_is_accepted(self):
        signer = make_signer(key_type="ec")
        response = verify_client_signature(_txn(), detached_cms(signer, DIGEST).dump(), _config())
        self.assertTrue(response.success)

    def test_rsa_pss_signature_is_accepted(self):
        signer = make_signer(prefer_pss=True)
        content_info = detached_cms(signer, DIGEST)
        algo = content_info["content"]["signer_infos"][0]["signature_algorithm"].signature_algo
        self.assertEqual(algo, "rsassa_pss")
        self.assertTrue(verify_client_signature(_txn(), content_info.dump(), _config()).success)

    def test_sha384_signature_matches_a_sha384_configuration(self):
        digest = hashlib.sha384(b"prepared pdf byterange").digest()
        signer = make_signer()
        pkcs7 = detached_cms(signer, digest, digest_algorithm="sha384").dump()
        response = verify_client_signature(
            _txn(document_hash=digest.hex()), pkcs7, _config(hash_algorithm="SHA384")
        )
        self.assertTrue(response.success)

    def test_tampered_ecdsa_signature_is_invalid(self):
        signer = make_signer(key_type="ec")
        content_info = detached_cms(signer, DIGEST)
        other = detached_cms(signer, hashlib.sha256(b"other").digest())
        # A well-formed signature, but over different signed attributes.
        content_info["content"]["signer_infos"][0]["signature"] = other["content"]["signer_infos"][
            0
        ]["signature"].native
        with self.assertRaises(ESignClientSignatureInvalid):
            verify_client_signature(_txn(), content_info.dump(), _config())

    def test_unsupported_digest_algorithm_is_invalid(self):
        signer = make_signer()
        content_info = detached_cms(signer, DIGEST)
        content_info["content"]["signer_infos"][0]["digest_algorithm"] = {"algorithm": "md5"}
        with self.assertRaises(ESignClientSignatureInvalid):
            verify_client_signature(_txn(), _reload(content_info).dump(), _config())


class StructureTests(SimpleTestCase):
    """A CMS that parses but is unusable is a client error, never a 500."""

    def setUp(self):
        self.signer = make_signer()

    def test_non_signed_data_content_is_invalid(self):
        blob = cms.ContentInfo({"content_type": "data", "content": b"hello"}).dump()
        with self.assertRaises(ESignClientSignatureInvalid):
            verify_client_signature(_txn(), blob, _config())

    def test_two_signers_are_invalid(self):
        content_info = detached_cms(self.signer, DIGEST)
        signer_info = content_info["content"]["signer_infos"][0]
        content_info["content"]["signer_infos"] = cms.SignerInfos([signer_info, signer_info])
        with self.assertRaises(ESignClientSignatureInvalid):
            verify_client_signature(_txn(), _reload(content_info).dump(), _config())

    def test_missing_signed_attributes_is_invalid(self):
        content_info = detached_cms(self.signer, DIGEST)
        content_info["content"]["signer_infos"][0]["signed_attrs"] = cms.CMSAttributes([])
        with self.assertRaises(ESignClientSignatureInvalid):
            verify_client_signature(_txn(), _reload(content_info).dump(), _config())

    def test_missing_message_digest_attribute_is_invalid(self):
        content_info = detached_cms(self.signer, DIGEST)
        signer_info = content_info["content"]["signer_infos"][0]
        kept = [a for a in signer_info["signed_attrs"] if a["type"].native != "message_digest"]
        signer_info["signed_attrs"] = cms.CMSAttributes(kept)
        with self.assertRaises(ESignClientSignatureInvalid):
            verify_client_signature(_txn(), _reload(content_info).dump(), _config())

    def test_non_hex_document_hash_is_invalid(self):
        pkcs7 = detached_cms(self.signer, DIGEST).dump()
        with self.assertRaises(ESignClientSignatureInvalid):
            verify_client_signature(_txn(document_hash="not-hex"), pkcs7, _config())

    def test_missing_certificates_are_invalid(self):
        content_info = detached_cms(self.signer, DIGEST)
        content_info["content"]["certificates"] = cms.CertificateSet([])
        with self.assertRaises(ESignClientSignatureInvalid):
            verify_client_signature(_txn(), _reload(content_info).dump(), _config())

    def test_signer_certificate_absent_among_several_is_invalid(self):
        content_info = detached_cms(self.signer, DIGEST)
        strangers = [make_signer(common_name=f"Other {i}").signing_cert for i in range(2)]
        content_info["content"]["certificates"] = cms.CertificateSet(
            [cms.CertificateChoices(name="certificate", value=cert) for cert in strangers]
        )
        with self.assertRaises(ESignClientSignatureInvalid):
            verify_client_signature(_txn(), _reload(content_info).dump(), _config())

    def test_signer_certificate_is_picked_from_several_by_sid(self):
        content_info = detached_cms(self.signer, DIGEST)
        stranger = make_signer(common_name="Other").signing_cert
        content_info["content"]["certificates"] = cms.CertificateSet(
            [
                cms.CertificateChoices(name="certificate", value=stranger),
                cms.CertificateChoices(name="certificate", value=self.signer.signing_cert),
            ]
        )
        response = verify_client_signature(_txn(), _reload(content_info).dump(), _config())
        self.assertEqual(response.response_audit["certificate_subject"], "CN=Judge Test")


class SignerIdentifierTests(SimpleTestCase):
    """``_matches_sid`` handles both identifier forms and never raises."""

    def setUp(self):
        self.cert = make_signer().signing_cert

    def test_issuer_and_serial_number_matches(self):
        sid = cms.SignerIdentifier(
            name="issuer_and_serial_number",
            value={"issuer": self.cert.issuer, "serial_number": self.cert.serial_number},
        )
        self.assertTrue(verify._matches_sid(self.cert, sid))

    def test_other_serial_number_does_not_match(self):
        sid = cms.SignerIdentifier(
            name="issuer_and_serial_number",
            value={"issuer": self.cert.issuer, "serial_number": self.cert.serial_number + 1},
        )
        self.assertFalse(verify._matches_sid(self.cert, sid))

    def test_subject_key_identifier_compares_the_key_identifier(self):
        sid = cms.SignerIdentifier(name="subject_key_identifier", value=b"\x01" * 20)
        # The factory certificate carries no SKI extension.
        self.assertFalse(verify._matches_sid(self.cert, sid))

    def test_errors_are_reported_as_no_match(self):
        self.assertFalse(verify._matches_sid(self.cert, object()))


class CertificatePolicyTests(SimpleTestCase):
    """Validity window and key usage."""

    def test_certificate_without_key_usage_is_permitted(self):
        signer = make_signer(include_key_usage=False)
        pkcs7 = detached_cms(signer, DIGEST).dump()
        self.assertTrue(verify_client_signature(_txn(), pkcs7, _config()).success)

    def test_non_repudiation_only_is_permitted(self):
        signer = make_signer(digital_signature=False, content_commitment=True)
        pkcs7 = detached_cms(signer, DIGEST).dump()
        self.assertTrue(verify_client_signature(_txn(), pkcs7, _config()).success)

    def test_not_yet_valid_certificate_is_not_permitted(self):
        future = datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=5)
        signer = make_signer(
            not_valid_before=future, not_valid_after=future + datetime.timedelta(days=30)
        )
        pkcs7 = detached_cms(signer, DIGEST).dump()
        with self.assertRaises(ESignCertificateNotPermitted):
            verify_client_signature(_txn(), pkcs7, _config())


class SigningTimeTests(SimpleTestCase):
    """``signed_at`` comes from the signingTime attribute when present."""

    def test_signing_time_attribute_is_reported(self):
        signer = make_signer()
        moment = datetime.datetime(2026, 1, 2, 3, 4, 5, tzinfo=datetime.UTC)
        content_info = asyncio.run(
            signer.async_sign(
                data_digest=DIGEST,
                digest_algorithm="sha256",
                signed_attr_settings=PdfCMSSignedAttributes(signing_time=moment),
                is_pdf_sig=False,
            )
        )
        response = verify_client_signature(_txn(), content_info.dump(), _config())
        self.assertEqual(response.signed_at, moment)

    def test_absent_signing_time_falls_back_to_now(self):
        before = datetime.datetime.now(datetime.UTC)
        pkcs7 = detached_cms(make_signer(), DIGEST).dump()
        response = verify_client_signature(_txn(), pkcs7, _config())
        self.assertGreaterEqual(response.signed_at, before)

    def test_provider_transaction_id_is_derived_from_the_row(self):
        transaction = _txn()
        pkcs7 = detached_cms(make_signer(), DIGEST).dump()
        response = verify_client_signature(transaction, pkcs7, _config())
        self.assertEqual(response.provider_transaction_id, f"dsc-{transaction.pk}")


class TrustRootLoadingTests(SimpleTestCase):
    """``DSC_ESIGN_TRUST_ROOTS`` may be a PEM bundle or a directory."""

    def _write(self, directory, name, *certs):
        path = os.path.join(directory, name)
        with open(path, "wb") as handle:
            for cert in certs:
                handle.write(pem.armor("CERTIFICATE", cert.dump()))
        return path

    def test_unset_loads_nothing(self):
        self.assertEqual(verify._load_trust_roots(""), [])

    def test_missing_file_is_skipped(self):
        self.assertEqual(verify._load_trust_roots("/nonexistent/roots.pem"), [])

    def test_bundle_with_several_certificates(self):
        certs = [make_signer(common_name=f"Root {i}").signing_cert for i in range(2)]
        with tempfile.TemporaryDirectory() as tmp:
            roots = verify._load_trust_roots(self._write(tmp, "bundle.pem", *certs))
        self.assertEqual([r.dump() for r in roots], [c.dump() for c in certs])

    def test_directory_of_pem_files(self):
        first = make_signer(common_name="Root A").signing_cert
        second = make_signer(common_name="Root B").signing_cert
        with tempfile.TemporaryDirectory() as tmp:
            self._write(tmp, "b.pem", second)
            self._write(tmp, "a.pem", first)
            roots = verify._load_trust_roots(tmp)
        # Sorted by file name so the result is deterministic.
        self.assertEqual([r.dump() for r in roots], [first.dump(), second.dump()])

    def test_signer_not_chaining_to_the_configured_root_is_refused(self):
        signer = make_signer()
        unrelated = make_signer(common_name="Unrelated Root").signing_cert
        pkcs7 = detached_cms(signer, DIGEST).dump()
        with tempfile.TemporaryDirectory() as tmp:
            bundle = self._write(tmp, "roots.pem", unrelated)
            config = DSCESignConfig(hash_algorithm="SHA256", trust_roots=bundle)
            with self.assertRaises(ESignCertificateNotPermitted):
                verify_client_signature(_txn(), pkcs7, config)

    def test_configured_roots_take_precedence_over_allow_untrusted(self):
        """With roots set, ``allow_untrusted_cert`` does not bypass the chain check."""
        signer = make_signer()
        unrelated = make_signer(common_name="Unrelated Root").signing_cert
        pkcs7 = detached_cms(signer, DIGEST).dump()
        with tempfile.TemporaryDirectory() as tmp:
            bundle = self._write(tmp, "roots.pem", unrelated)
            config = _config(trust_roots=bundle)
            with self.assertRaises(ESignCertificateNotPermitted):
                verify_client_signature(_txn(), pkcs7, config)

    def test_cms_certificates_of_empty_set(self):
        signed_data = cms.SignedData({"version": "v1", "digest_algorithms": [], "signer_infos": []})
        self.assertEqual(verify._cms_certificates(signed_data), [])


class RegisteredBindingEdgeTests(SimpleTestCase):
    """Fingerprint comparison for the registered-DSC binding."""

    def test_fingerprint_comparison_is_case_insensitive(self):
        signer = make_signer()
        content_info = detached_cms(signer, DIGEST)
        fingerprint = hashlib.sha256(signer.signing_cert.dump()).hexdigest().upper()
        config = _config(
            require_registered_cert=True,
            identity_resolver="addon.dsc_esign.tests.test_verify_edge_cases.resolve_from_txn",
        )
        response = verify_client_signature(
            _txn(fingerprints=[fingerprint]), content_info.dump(), config
        )
        self.assertTrue(response.success)

    def test_a_different_registered_certificate_is_refused(self):
        pkcs7 = detached_cms(make_signer(), DIGEST).dump()
        config = _config(
            require_registered_cert=True,
            identity_resolver="addon.dsc_esign.tests.test_verify_edge_cases.resolve_from_txn",
        )
        with self.assertRaises(ESignCertificateNotPermitted):
            verify_client_signature(_txn(fingerprints=["ab" * 32]), pkcs7, config)


def resolve_from_txn(transaction):
    """Resolver used by dotted path: the fingerprints carried on the test row."""

    return transaction.fingerprints
