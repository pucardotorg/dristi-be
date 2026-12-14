"""TaskService store behaviour (spec 0041 #4, #11)."""

import uuid

import pytest
from django.core.exceptions import ValidationError

from apps.api.errors import BusinessError
from apps.workflows import signals
from apps.workflows.enums import ClosedReason, TaskStatus
from apps.workflows.models import CaseTask, CaseTaskUser
from apps.workflows.services.tasks import TaskService

from .conftest import ctx

pytestmark = pytest.mark.django_db

REF = ("CASE_PARTICIPANT", uuid.uuid4())


def _open(case, user, reference=REF, slot_label="Complainant 1"):
    return TaskService.open(
        case=case,
        task_key="sign_complaint",
        users=[user],
        reference=reference,
        context=ctx(case, slot_label),
    )


def test_open_renders_name_and_link(case, user, sign_def):
    task = _open(case, user)
    assert task.name == "Sign case file for Ramesh v. Suresh"
    assert task.link == f"/cases/{case.pk}/sign"
    assert task.status == TaskStatus.OPEN
    assert set(task.task_users.values_list("user_id", flat=True)) == {user.pk}


def test_open_is_idempotent_per_reference(case, user, other_user, sign_def):
    first = _open(case, user)
    second = TaskService.open(
        case=case,
        task_key="sign_complaint",
        users=[other_user],
        reference=REF,
        context=ctx(case),
    )
    assert first.pk == second.pk
    assert CaseTask.objects.filter(case=case, status=TaskStatus.OPEN).count() == 1
    # Users are refreshed on the idempotent return.
    assert set(second.task_users.values_list("user_id", flat=True)) == {other_user.pk}


def test_same_reference_in_two_cases(case, other_case, user, sign_def):
    """An advocate slot's reference repeats across cases (D6)."""
    _open(case, user)
    _open(other_case, user)
    assert CaseTask.objects.filter(status=TaskStatus.OPEN, reference_id=REF[1]).count() == 2


def test_context_failing_schema_is_refused(case, user, sign_def):
    with pytest.raises(ValidationError):
        TaskService.open(
            case=case,
            task_key="sign_complaint",
            users=[user],
            reference=REF,
            context={"case_id": str(case.pk)},  # missing case_name, slot_label
        )
    assert not CaseTask.objects.filter(case=case).exists()


def test_complete_sets_completed_by(case, user, sign_def):
    _open(case, user)
    task = TaskService.complete_for(case=case, task_key="sign_complaint", reference=REF, actor=user)
    assert task.status == TaskStatus.COMPLETED
    assert task.completed_by_id == user.pk
    assert task.completed_at is not None


def test_closed_task_never_reopens(case, user, sign_def):
    """A new round opens a new task; the completed one stays closed (#2.4)."""
    _open(case, user)
    TaskService.complete_for(case=case, task_key="sign_complaint", reference=REF, actor=user)
    again = _open(case, user)
    assert CaseTask.objects.filter(case=case).count() == 2
    assert again.status == TaskStatus.OPEN


def test_complete_for_missing_returns_none(case, sign_def):
    assert TaskService.complete_for(case=case, task_key="sign_complaint", reference=REF) is None


def test_expire_for_marks_reason(case, user, sign_def):
    _open(case, user, reference=("CASE_PARTICIPANT", uuid.uuid4()))
    _open(case, user, reference=("CASE_PARTICIPANT", uuid.uuid4()))
    expired = TaskService.expire_for(
        case=case, task_key="sign_complaint", reason=ClosedReason.SUPERSEDED
    )
    assert len(expired) == 2
    assert all(task.status == TaskStatus.EXPIRED for task in expired)
    assert all(task.closed_reason == ClosedReason.SUPERSEDED for task in expired)


def test_expire_for_missing_returns_empty(case, sign_def):
    assert (
        TaskService.expire_for(case=case, task_key="sign_complaint", reason=ClosedReason.SUPERSEDED)
        == []
    )


def test_complete_acts_on_archived_task(case, user, sign_def):
    task = _open(case, user)
    TaskService.archive(task, actor=user)
    completed = TaskService.complete_for(
        case=case, task_key="sign_complaint", reference=REF, actor=user
    )
    assert completed.pk == task.pk
    assert completed.status == TaskStatus.COMPLETED


def test_archive_then_restore(case, user, sign_def):
    task = _open(case, user)
    TaskService.archive(task, actor=user)
    assert task.status == TaskStatus.ARCHIVED
    TaskService.restore(task, actor=user)
    assert task.status == TaskStatus.OPEN


def test_open_reuses_an_archived_task(case, user, sign_def):
    """Opening again while archived returns the same row, never a duplicate."""
    task = _open(case, user)
    TaskService.archive(task, actor=user)
    again = _open(case, user)
    assert again.pk == task.pk
    assert CaseTask.objects.filter(case=case, reference_id=REF[1]).count() == 1


def test_complete_closes_the_archived_task(case, user, sign_def):
    """A slot signed after its task was archived completes that task, not a copy."""
    task = _open(case, user)
    TaskService.archive(task, actor=user)
    completed = TaskService.complete_for(
        case=case, task_key="sign_complaint", reference=REF, actor=user
    )
    assert completed.pk == task.pk
    assert completed.status == TaskStatus.COMPLETED
    assert CaseTask.objects.filter(case=case, reference_id=REF[1]).count() == 1


def test_archive_non_open_is_refused(case, user, sign_def):
    task = _open(case, user)
    TaskService.complete_for(case=case, task_key="sign_complaint", reference=REF, actor=user)
    task.refresh_from_db()
    with pytest.raises(BusinessError) as exc:
        TaskService.archive(task, actor=user)
    assert exc.value.error.code == "E08011"


def test_restore_non_archived_is_refused(case, user, sign_def):
    task = _open(case, user)
    with pytest.raises(BusinessError) as exc:
        TaskService.restore(task, actor=user)
    assert exc.value.error.code == "E08011"


def test_set_users_replaces(case, user, other_user, sign_def):
    task = _open(case, user)
    TaskService.set_users(task, [other_user])
    assert set(task.task_users.values_list("user_id", flat=True)) == {other_user.pk}
    TaskService.set_users(task, [])
    assert not task.task_users.exists()


def test_empty_users_allowed(case, sign_def):
    task = TaskService.open(
        case=case, task_key="sign_complaint", users=[], reference=REF, context=ctx(case)
    )
    assert task.status == TaskStatus.OPEN
    assert not CaseTaskUser.objects.filter(task=task).exists()


def test_task_opened_sent_only_on_commit(case, user, sign_def, django_capture_on_commit_callbacks):
    received = []
    signals.task_opened.connect(lambda sender, task, **kw: received.append(task), weak=False)
    with django_capture_on_commit_callbacks(execute=True):
        _open(case, user)
    assert len(received) == 1
