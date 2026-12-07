"""A person's own templates (spec 0039 #3.6, ``templates.md``): keeping and finding them."""

import pytest

from apps.api.errors import BusinessError
from apps.orders import conf, rendering
from apps.orders.models import TextTemplate
from apps.orders.services import templates

from .factories import code, field

pytestmark = pytest.mark.django_db


@pytest.fixture
def template(drafter):
    return templates.create(drafter, name="called", body="<p>Called.</p>")


def test_a_template_is_offered_on_the_order_text_where_it_was_created(drafter, template):
    """``TMP-14``: the screens are not chosen; on the order text, every case type by default."""
    row = TextTemplate.objects.get(pk=template.pk)
    assert (row.screens, row.case_type) == (["ORDER_TEXT"], "")


def test_an_edit_changes_only_the_fields_it_names(drafter, template):
    templates.update(drafter, template.pk, body="<p>Called again.</p>")
    row = TextTemplate.objects.get(pk=template.pk)
    assert (row.name, row.body, row.screens, row.case_type) == (
        "called",
        "<p>Called again.</p>",
        ["ORDER_TEXT"],
        "",
    )
    assert row.updated_by == drafter


def test_an_edit_cannot_move_a_template_to_another_screen(drafter, template):
    """``TMP-14``: the user does not choose screens for a template."""
    templates.update(drafter, template.pk, screens=["DIARY_ENTRY"])
    assert TextTemplate.objects.get(pk=template.pk).screens == ["ORDER_TEXT"]


def test_an_edit_does_not_overwrite_a_field_another_edit_changed(drafter, template, monkeypatch):
    """Another request renames the template while this one is changing its body."""
    real = rendering.sanitize_html

    def rename_meanwhile(html, **kwargs):
        TextTemplate.objects.filter(pk=template.pk).update(name="renamed")
        return real(html, **kwargs)

    monkeypatch.setattr(rendering, "sanitize_html", rename_meanwhile)
    templates.update(drafter, template.pk, body="<p>Heard.</p>")
    row = TextTemplate.objects.get(pk=template.pk)
    assert (row.name, row.body) == ("renamed", "<p>Heard.</p>")


def test_a_rename_onto_another_template_is_refused(drafter, template):
    other = templates.create(drafter, name="adjourned", body="<p>x</p>")
    with pytest.raises(BusinessError) as excinfo:
        templates.update(drafter, other.pk, name="CALLED")
    assert code(excinfo) == "E14018"
    assert TextTemplate.objects.get(pk=other.pk).name == "adjourned"


def test_only_the_owner_may_edit(drafter, filler, template):
    from rest_framework.exceptions import NotFound

    with pytest.raises(NotFound):
        templates.update(filler, template.pk, name="mine")
    assert TextTemplate.objects.get(pk=template.pk).name == "called"


def test_a_template_for_one_case_type_is_offered_only_in_that_case_type(drafter, template):
    """``TMP-09``, ``TMP-12``: one case type, or every case type when empty."""
    cheque = templates.create(drafter, name="cheque", body="<p>x</p>", case_type="CHEQUE_BOUNCE")
    other = templates.create(drafter, name="other", body="<p>y</p>", case_type="OTHER_TYPE")

    def names(**kwargs):
        return [row.name for row in templates.list_for(drafter, **kwargs)]

    assert names() == ["called", "cheque", "other"]
    assert names(case_type="CHEQUE_BOUNCE") == ["called", "cheque"]
    templates.update(drafter, cheque.pk, case_type="")
    assert names(case_type="OTHER_TYPE") == ["called", "cheque", "other"]
    assert names(screen="ORDER_TEXT", search="oth") == [other.name]
    assert names(screen="ADDITIONAL_DETAILS") == []


def test_a_body_larger_than_the_order_text_may_be_is_refused(drafter, template):
    # Short paragraphs: printable, so only the size refuses it.
    too_large = "<p>x</p>" * (conf.text_max_bytes() // len("<p>x</p>") + 1)
    with pytest.raises(BusinessError) as excinfo:
        templates.create(drafter, name="long", body=too_large)
    assert (code(excinfo), field(excinfo)) == ("E14020", "body")
    with pytest.raises(BusinessError) as excinfo:
        templates.update(drafter, template.pk, body=too_large)
    assert (code(excinfo), field(excinfo)) == ("E14020", "body")
    assert TextTemplate.objects.get(pk=template.pk).body == "<p>Called.</p>"
