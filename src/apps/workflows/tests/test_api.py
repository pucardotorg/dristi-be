"""GET /tasks/, counts, archive and restore (spec 0041 #6, #11)."""

import uuid

import pytest
from django.urls import reverse

from apps.workflows.enums import CaseSide, TaskStatus
from apps.workflows.models import CaseTask
from apps.workflows.services.tasks import TaskService

from .conftest import ctx

pytestmark = pytest.mark.django_db


def _open(case, users, slot_label="Complainant 1", reference=None):
    return TaskService.open(
        case=case,
        task_key="sign_complaint",
        users=users,
        reference=reference or ("CASE_PARTICIPANT", uuid.uuid4()),
        context=ctx(case, slot_label),
        side=CaseSide.COMPLAINANT,
    )


def _results(response):
    return response.json()["results"]


def test_filing_side_sees_same_side_task_without_can_act(case, user, sign_def, client_for):
    # The case's filer is on the complainant side, so sees the task even with
    # no users set; only a user of the task may act (#6).
    _open(case, users=[])
    client = client_for(user)

    rows = _results(client.get(reverse("tasks-list")))

    assert len(rows) == 1
    assert rows[0]["can_act"] is False
    assert rows[0]["slot_label"] == "Complainant 1"
    # mine=true keeps only tasks the caller can act on.
    assert _results(client.get(reverse("tasks-list"), {"mine": "true"})) == []


def test_a_user_of_the_task_can_act(case, user, sign_def, client_for):
    _open(case, users=[user])
    client = client_for(user)

    (row,) = _results(client.get(reverse("tasks-list")))

    assert row["can_act"] is True
    assert row["task_key"] == "sign_complaint"
    assert len(_results(client.get(reverse("tasks-list"), {"mine": "true"}))) == 1


def test_category_filter(case, user, sign_def, client_for):
    _open(case, users=[user])
    client = client_for(user)

    assert len(_results(client.get(reverse("tasks-list"), {"category": "SIGN"}))) == 1
    assert _results(client.get(reverse("tasks-list"), {"category": "PAY"})) == []


def test_counts(case, user, sign_def, client_for):
    _open(case, users=[user])
    client = client_for(user)

    data = client.get(reverse("tasks-counts")).json()

    assert data["by_task"] == {"sign_complaint": 1}
    assert data["by_category"] == {"SIGN": 1}


def test_archive_then_restore(case, user, sign_def, client_for):
    task = _open(case, users=[user])
    client = client_for(user)

    archived = client.post(reverse("tasks-archive", args=[task.pk]))
    assert archived.status_code == 200
    assert CaseTask.objects.get(pk=task.pk).status == TaskStatus.ARCHIVED

    # Archiving again is a conflict.
    again = client.post(reverse("tasks-archive", args=[task.pk]))
    assert again.status_code == 409
    assert again.json()["errors"][0]["code"] == "E08011"

    restored = client.post(reverse("tasks-restore", args=[task.pk]))
    assert restored.status_code == 200
    assert CaseTask.objects.get(pk=task.pk).status == TaskStatus.OPEN


def test_archive_by_someone_who_only_sees_it_is_403(case, user, sign_def, client_for):
    # The filer sees the task (complainant side) but is not one of its users.
    task = _open(case, users=[])
    client = client_for(user)

    response = client.post(reverse("tasks-archive", args=[task.pk]))

    assert response.status_code == 403
    assert response.json()["errors"][0]["code"] == "E08010"


def test_a_stranger_cannot_see_or_archive(case, other_user, sign_def, client_for):
    task = _open(case, users=[])
    client = client_for(other_user)

    assert _results(client.get(reverse("tasks-list"))) == []
    assert client.post(reverse("tasks-archive", args=[task.pk])).status_code == 404
