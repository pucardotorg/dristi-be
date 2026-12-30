"""Model tests: versioning, constraints and the job status lifecycle (#2, #3)."""

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.pdf.exceptions import PDFJobStateError
from apps.pdf.models import PDFJob, PDFJobRecord, PDFJobStatus, PDFTemplate, PDFTemplateVersion
from apps.pdf.tests.factories import DATA_CONFIG, FORMAT_CONFIG, make_template

pytestmark = pytest.mark.django_db


def make_job(version, **overrides):
    defaults = {
        "key": version.template.key,
        "template_version": version,
        "tenant_id": "kl",
        "reuse_key": "x" * 64,
    }
    defaults.update(overrides)
    return PDFJob.objects.create(**defaults)


class TestTemplateVersion:
    def test_versions_are_numbered_and_only_latest_active_stays_active(self):
        first = make_template()
        second = make_template()
        first.refresh_from_db()

        assert (first.version, second.version) == (1, 2)
        assert not first.is_active
        assert second.is_active

    def test_reactivating_an_old_version_deactivates_the_current_one(self):
        first = make_template()
        second = make_template()
        first.refresh_from_db()
        first.is_active = True
        first.save()
        second.refresh_from_db()

        assert first.is_active and not second.is_active

    def test_single_active_version_is_enforced_by_the_database(self):
        version = make_template()
        with pytest.raises(IntegrityError), transaction.atomic():
            PDFTemplateVersion.objects.bulk_create(
                [
                    PDFTemplateVersion(
                        template=version.template,
                        version=2,
                        format_config=FORMAT_CONFIG,
                        is_active=True,
                    )
                ]
            )

    def test_invalid_format_config_is_rejected_on_save(self):
        template = PDFTemplate.objects.create(key="broken", name="Broken")
        with pytest.raises(ValidationError) as excinfo:
            PDFTemplateVersion.objects.create(
                template=template, format_config={"body": [{"type": "nope"}]}
            )
        assert "format_config" in excinfo.value.message_dict

    def test_invalid_data_config_is_rejected_on_save(self):
        template = PDFTemplate.objects.create(key="broken", name="Broken")
        with pytest.raises(ValidationError) as excinfo:
            PDFTemplateVersion.objects.create(
                template=template,
                format_config=FORMAT_CONFIG,
                data_config={"mappings": [{"type": "direct", "target": "x", "path": "$[["}]},
            )
        assert "data_config" in excinfo.value.message_dict

    def test_used_version_configuration_is_immutable(self):
        version = make_template()
        make_job(version)
        version.format_config = {**FORMAT_CONFIG, "page": {"size": "A5"}}
        with pytest.raises(ValidationError):
            version.save()

    def test_unused_version_can_still_be_edited(self):
        version = make_template()
        version.data_config = {**DATA_CONFIG, "sync_render": False}
        version.save()
        version.refresh_from_db()
        assert version.data_config["sync_render"] is False

    def test_used_version_can_still_be_deactivated(self):
        version = make_template()
        make_job(version)
        version.is_active = False
        version.save()
        version.refresh_from_db()
        assert not version.is_active

    def test_template_key_format_is_validated(self):
        template = PDFTemplate(key="Not A Key", name="x")
        with pytest.raises(ValidationError):
            template.full_clean()


def _config(*mappings):
    return {"mappings": list(mappings)}


FORMAT = {"body": [{"type": "paragraph", "text": "x"}]}
FILE_FROM_DATA = {
    "type": "image",
    "target": "photo",
    "source": "data.photo_id",
    "source_type": "file",
}
FILE_CONSTANT = {
    "type": "image",
    "target": "seal",
    "source": "'seal-file-id'",
    "source_type": "file",
}
API_WITH_CREDENTIALS_FROM_DATA = {
    "type": "external_api",
    "target": "person",
    "url": "https://hrms.internal/people/{{ data.person_id }}",
    "credentials": "hrms",
}


class TestApiTemplates:
    """What a template opened to the API may read (spec 0016 "Access", PD-4)."""

    @pytest.mark.parametrize(
        "mappings",
        [
            [FILE_FROM_DATA],
            [API_WITH_CREDENTIALS_FROM_DATA],
            # A fixed URL still sends the caller's tenant_id as X-Tenant-Id.
            [{**API_WITH_CREDENTIALS_FROM_DATA, "url": "https://hrms.internal/court"}],
            # Parameters count as much as the URL.
            [
                {
                    "type": "external_api",
                    "target": "person",
                    "url": "https://hrms.internal/people",
                    "params": {"id": "{{ data.person_id }}"},
                    "credentials": "hrms",
                }
            ],
            # Followed through earlier targets: a direct mapping reads data.
            [
                {"type": "direct", "target": "pid", "path": "$.photo_id"},
                {**FILE_FROM_DATA, "source": "pid"},
            ],
            [
                {"type": "derived", "target": "pid", "expression": "meta.tenant_id ~ '-x'"},
                {**FILE_FROM_DATA, "source": "pid"},
            ],
            # A target named like a Jinja global replaces the global at render time.
            [
                {"type": "direct", "target": "dict", "path": "$.photo_id"},
                {**FILE_FROM_DATA, "source": "dict"},
            ],
        ],
        ids=[
            "file_id",
            "credentials_url",
            "credentials_fixed_url",
            "credentials_params",
            "via_direct",
            "via_meta",
            "via_shadowed_global",
        ],
    )
    def test_version_reading_with_a_reference_from_data_is_refused(self, mappings):
        make_template("on-api", FORMAT, _config(), api_enabled=True)
        with pytest.raises(ValidationError) as exc:
            make_template("on-api", FORMAT, _config(*mappings))
        [message] = exc.value.message_dict["data_config"]
        assert "a template on the API cannot" in message

    @pytest.mark.parametrize(
        "mappings",
        [
            [FILE_CONSTANT],
            # Without credentials the call carries nothing the caller lacks.
            [{key: v for key, v in API_WITH_CREDENTIALS_FROM_DATA.items() if key != "credentials"}],
            # A URL image is the outbound-fetch concern of pdf.W001, not this rule.
            [{**FILE_FROM_DATA, "source_type": "url"}],
            [
                {"type": "derived", "target": "sid", "expression": "'seal-' ~ 'id'"},
                {**FILE_CONSTANT, "source": "sid"},
            ],
            # A Jinja global no target shadows is a constant.
            [{**FILE_CONSTANT, "source": "'seal-' ~ (range(2) | list | length)"}],
        ],
        ids=[
            "constant_file",
            "no_credentials",
            "url_image",
            "constant_target",
            "unshadowed_global",
        ],
    )
    def test_version_reading_only_configuration_is_allowed(self, mappings):
        make_template("on-api", FORMAT, _config(), api_enabled=True)
        assert make_template("on-api", FORMAT, _config(*mappings)).is_active

    def test_templates_off_the_api_are_not_limited(self):
        version = make_template("in-process", FORMAT, _config(FILE_FROM_DATA))
        assert version.is_active
        assert not version.template.api_enabled

    def test_enabling_is_refused_when_the_active_version_fails(self):
        template = make_template("in-process", FORMAT, _config(FILE_FROM_DATA)).template
        template.api_enabled = True
        with pytest.raises(ValidationError) as exc:
            template.save()
        assert "api_enabled" in exc.value.message_dict
        template.refresh_from_db()
        assert not template.api_enabled

    def test_enabling_is_allowed_when_the_active_version_passes(self):
        template = make_template("in-process", FORMAT, _config(FILE_CONSTANT)).template
        template.api_enabled = True
        template.save()
        template.refresh_from_db()
        assert template.api_enabled

    def test_enabling_is_allowed_without_an_active_version(self):
        version = make_template("in-process", FORMAT, _config(FILE_FROM_DATA))
        version.is_active = False
        version.save()
        template = version.template
        template.api_enabled = True
        template.save()
        template.refresh_from_db()
        assert template.api_enabled

    def test_a_failing_version_cannot_be_activated_later(self):
        template = make_template(
            "on-api", FORMAT, _config(FILE_CONSTANT), api_enabled=True
        ).template
        with pytest.raises(ValidationError):
            PDFTemplateVersion.objects.create(
                template=template,
                format_config=FORMAT,
                data_config=_config(FILE_FROM_DATA),
                is_active=False,
            )

    def test_templates_start_off_the_api(self):
        assert PDFTemplate._meta.get_field("api_enabled").default is False


class TestImageHostCheck:
    """``pdf.W001``: an API template fetches image URLs from any host in production."""

    URL_IMAGE = {"type": "image", "target": "logo", "source": "data.logo", "source_type": "url"}

    @pytest.fixture
    def production(self, settings, monkeypatch):
        from apps.pdf import checks

        monkeypatch.setattr(checks, "is_production_settings", lambda: True)
        settings.PDF_FETCH_ALLOWED_HOSTS = []

    def run(self):
        from apps.pdf.checks import check_api_image_hosts

        return [message.id for message in check_api_image_hosts(None, databases=["default"])]

    def test_warns_for_an_api_template_fetching_urls(self, production):
        make_template("on-api", FORMAT, _config(self.URL_IMAGE), api_enabled=True)
        assert self.run() == ["pdf.W001"]

    def test_silent_with_allowed_hosts(self, production, settings):
        settings.PDF_FETCH_ALLOWED_HOSTS = ["images.example"]
        make_template("on-api", FORMAT, _config(self.URL_IMAGE), api_enabled=True)
        assert self.run() == []

    def test_silent_for_templates_off_the_api(self, production):
        make_template("in-process", FORMAT, _config(self.URL_IMAGE))
        assert self.run() == []

    def test_silent_outside_production(self, settings):
        settings.PDF_FETCH_ALLOWED_HOSTS = []
        make_template("on-api", FORMAT, _config(self.URL_IMAGE), api_enabled=True)
        assert self.run() == []


class TestJobLifecycle:
    @pytest.fixture
    def job(self):
        return make_job(make_template())

    def test_happy_path_sets_timestamps(self, job):
        job.transition_to(PDFJobStatus.QUEUED)
        assert job.queued_at is not None
        job.transition_to(PDFJobStatus.PROCESSING)
        assert job.started_at is not None
        job.transition_to(PDFJobStatus.COMPLETED)
        assert job.completed_at is not None
        assert job.is_terminal

    @pytest.mark.parametrize(
        "path",
        [
            [PDFJobStatus.COMPLETED],
            [PDFJobStatus.QUEUED, PDFJobStatus.COMPLETED],
            [
                PDFJobStatus.QUEUED,
                PDFJobStatus.PROCESSING,
                PDFJobStatus.COMPLETED,
                PDFJobStatus.FAILED,
            ],
            [PDFJobStatus.CANCELLED, PDFJobStatus.QUEUED],
        ],
    )
    def test_invalid_transitions_raise(self, job, path):
        with pytest.raises(PDFJobStateError):
            for status in path:
                job.transition_to(status)

    @pytest.mark.parametrize("status", [PDFJobStatus.QUEUED, PDFJobStatus.PROCESSING])
    def test_active_jobs_can_be_cancelled(self, job, status):
        job.transition_to(PDFJobStatus.QUEUED)
        if status == PDFJobStatus.PROCESSING:
            job.transition_to(PDFJobStatus.PROCESSING)
        job.transition_to(PDFJobStatus.CANCELLED)
        assert job.status == PDFJobStatus.CANCELLED

    def test_partial_success_requires_a_multi_record_bulk_job(self, job):
        job.transition_to(PDFJobStatus.QUEUED)
        job.transition_to(PDFJobStatus.PROCESSING)
        with pytest.raises(PDFJobStateError):
            job.transition_to(PDFJobStatus.PARTIAL_SUCCESS)

        job.is_bulk, job.total_count = True, 5
        job.transition_to(PDFJobStatus.PARTIAL_SUCCESS)
        assert job.status == PDFJobStatus.PARTIAL_SUCCESS

    def test_partial_success_on_single_job_is_rejected_by_the_database(self):
        version = make_template()
        with pytest.raises(IntegrityError), transaction.atomic():
            make_job(version, status=PDFJobStatus.PARTIAL_SUCCESS, is_bulk=False)


def test_record_sequence_is_unique_per_job():
    job = make_job(make_template(), is_bulk=True, total_count=4)
    PDFJobRecord.objects.create(job=job, sequence=0, count=2)
    with pytest.raises(IntegrityError), transaction.atomic():
        PDFJobRecord.objects.create(job=job, sequence=0, count=2)
