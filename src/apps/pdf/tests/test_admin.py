"""Admin: saving a template page with its read-only version list (spec 0016 PD-3, PD-4)."""

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from apps.pdf.models import PDFTemplate, PDFTemplateVersion
from apps.pdf.tests.factories import make_template

pytestmark = pytest.mark.django_db

FORMAT = {"body": [{"type": "paragraph", "text": "x"}]}
FILE_FROM_DATA = {
    "mappings": [
        {"type": "image", "target": "photo", "source": "data.photo_id", "source_type": "file"}
    ]
}
FILE_CONSTANT = {
    "mappings": [
        {"type": "image", "target": "seal", "source": "'seal-file-id'", "source_type": "file"}
    ]
}


@pytest.fixture
def admin_client():
    user = get_user_model().objects.create_superuser(
        mobile_number="+919999900001", password="x", name="Admin"
    )
    client = Client()
    client.force_login(user)
    return client


def _put(data, name, value):
    """Set ``name`` as a browser would submit ``value`` (unchecked boxes are omitted)."""
    if isinstance(value, bool):
        if value:
            data[name] = "on"
        else:
            data.pop(name, None)
    elif value is not None:
        data[name] = getattr(value, "pk", value)


def _post_change(client, template, **changes):
    """Submit the template's change form as rendered, with ``changes`` applied."""
    url = reverse("admin:pdf_pdftemplate_change", args=[template.pk])
    page = client.get(url)
    data = {}
    form = page.context["adminform"].form
    for name, field in form.fields.items():
        _put(data, name, form.initial.get(name, field.initial))
    for inline in page.context["inline_admin_formsets"]:
        formset = inline.formset
        for name, value in formset.management_form.initial.items():
            data[f"{formset.prefix}-{name}"] = value
        for row in formset.forms:
            for name, field in row.fields.items():
                _put(data, row.add_prefix(name), row.initial.get(name, field.initial))
    for name, value in changes.items():
        _put(data, name, value)
    return client.post(url, data)


def _old_failing_version(key, active_config, **template_kwargs):
    """A template whose inactive v1 fails PD-4 and whose active v2 passes."""
    template = make_template(key, FORMAT, FILE_FROM_DATA).template
    PDFTemplateVersion.objects.create(
        template=template, format_config=FORMAT, data_config=active_config
    )
    if template_kwargs:
        PDFTemplate.objects.filter(pk=template.pk).update(**template_kwargs)
        template.refresh_from_db()
    return template


def test_enabling_is_refused_on_the_form_when_the_active_version_fails(admin_client):
    template = make_template("in-process", FORMAT, FILE_FROM_DATA).template
    response = _post_change(admin_client, template, api_enabled=True)
    assert response.status_code == 200
    assert "api_enabled" in response.context["adminform"].form.errors
    template.refresh_from_db()
    assert not template.api_enabled


def test_enabling_is_allowed_when_only_an_inactive_version_fails(admin_client):
    template = _old_failing_version("in-process", FILE_CONSTANT)
    response = _post_change(admin_client, template, api_enabled=True)
    assert response.status_code == 302
    template.refresh_from_db()
    assert template.api_enabled


def test_an_enabled_template_with_an_old_failing_version_can_be_renamed(admin_client):
    template = _old_failing_version("on-api", FILE_CONSTANT, api_enabled=True)
    response = _post_change(admin_client, template, name="Renamed")
    assert response.status_code == 302
    template.refresh_from_db()
    assert template.name == "Renamed"


def test_the_version_list_still_links_to_each_version(admin_client):
    version = make_template("in-process", FORMAT, FILE_CONSTANT)
    page = admin_client.get(reverse("admin:pdf_pdftemplate_change", args=[version.template.pk]))
    assert page.status_code == 200
    assert (
        reverse("admin:pdf_pdftemplateversion_change", args=[version.pk]) in page.content.decode()
    )
