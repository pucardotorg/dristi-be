"""Employee accounts: the model rule, ``create_employee`` and the Employee admin (spec 0042)."""

import pytest
from django.contrib.admin.sites import site
from django.db import IntegrityError, transaction
from django.test import RequestFactory
from django.urls import reverse
from rest_framework.test import APIClient

from apps.users.models import Employee, RegistrationStatus, Role, User
from apps.users.services.terms import accept_current_terms

EMPLOYEE_MOBILE = "+919800000001"
CITIZEN_MOBILE = "+919800000002"
PASSWORD = "court-staff-passphrase"
INLINES = {
    f"{prefix}-{key}": "0"
    for prefix in ("courtroom_assignments", "role_assignments")
    for key in ("TOTAL_FORMS", "INITIAL_FORMS")
}


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser(mobile_number="+919000000001", name="admin", password="x")


@pytest.fixture
def admin_client(client, superuser):
    client.force_login(superuser)
    return client


@pytest.fixture
def employee(db):
    return User.objects.create_employee(
        EMPLOYEE_MOBILE, PASSWORD, name="Bench Clerk", email="clerk@court.example"
    )


def add_form(**overrides):
    data = {
        "mobile_number": EMPLOYEE_MOBILE,
        "name": "Bench Clerk",
        "email": "clerk@court.example",
        "password1": PASSWORD,
        "password2": PASSWORD,
    }
    data.update(overrides)
    return data


class TestCreateEmployee:
    def test_creates_a_complete_non_staff_employee(self, employee):
        assert employee.is_employee
        assert employee.registration_status == RegistrationStatus.COMPLETE
        assert employee.role is None
        assert not employee.is_staff
        assert not employee.is_superuser
        assert employee.check_password(PASSWORD)

    def test_ignores_privileges_passed_in(self, db):
        user = User.objects.create_employee(
            EMPLOYEE_MOBILE, PASSWORD, name="Bench Clerk", is_staff=True, is_superuser=True
        )
        assert not user.is_staff
        assert not user.is_superuser

    def test_requires_a_name(self, db):
        with pytest.raises(ValueError):
            User.objects.create_employee(EMPLOYEE_MOBILE, PASSWORD, name="")


class TestEmployeeIsNotCitizen:
    def test_role_refused_at_the_database(self, employee):
        employee.role = Role.LITIGANT
        with pytest.raises(IntegrityError), transaction.atomic():
            employee.save()

    def test_unfinished_registration_refused_at_the_database(self, employee):
        employee.registration_status = RegistrationStatus.PENDING_PROFILE
        with pytest.raises(IntegrityError), transaction.atomic():
            employee.save()

    def test_citizens_unaffected(self, db):
        user = User.objects.create_user(CITIZEN_MOBILE, role=Role.LITIGANT)
        assert not user.is_employee


class TestEmployeeAdmin:
    add_url = reverse("admin:users_employee_add")

    def change_url(self, user):
        return reverse("admin:users_employee_change", args=(user.pk,))

    def test_add_creates_employee(self, admin_client, superuser):
        response = admin_client.post(self.add_url, add_form())

        employee = User.objects.get(mobile_number=EMPLOYEE_MOBILE)
        assert response.status_code == 302
        assert employee.is_employee
        assert employee.registration_status == RegistrationStatus.COMPLETE
        assert not employee.is_staff
        assert employee.check_password(PASSWORD)
        assert employee.created_by == superuser
        assert employee.updated_by == superuser

    def test_blank_email_is_stored_as_none(self, admin_client):
        admin_client.post(self.add_url, add_form(email=""))
        assert User.objects.get(mobile_number=EMPLOYEE_MOBILE).email is None

    @pytest.mark.parametrize(
        ("overrides", "field"),
        [
            ({"password2": "something-else-entirely"}, "password2"),
            ({"password1": "12345678", "password2": "12345678"}, "password2"),
            ({"name": ""}, "name"),
            ({"mobile_number": "9800000001"}, "mobile_number"),
        ],
    )
    def test_add_refuses_bad_input(self, admin_client, overrides, field):
        response = admin_client.post(self.add_url, add_form(**overrides))

        assert response.status_code == 200
        assert field in response.context["adminform"].form.errors
        assert not User.objects.filter(is_employee=True).exists()

    def test_add_refuses_a_citizens_mobile_number(self, admin_client):
        User.objects.create_user(EMPLOYEE_MOBILE)

        response = admin_client.post(self.add_url, add_form())

        assert "mobile_number" in response.context["adminform"].form.errors
        assert not User.objects.filter(is_employee=True).exists()

    def test_add_refuses_an_email_taken_in_another_case(self, admin_client):
        User.objects.create_user(CITIZEN_MOBILE, email="Clerk@Court.example")

        response = admin_client.post(self.add_url, add_form())

        assert "email" in response.context["adminform"].form.errors

    def test_list_shows_employees_only(self, admin_client, employee):
        User.objects.create_user(CITIZEN_MOBILE)

        response = admin_client.get(reverse("admin:users_employee_changelist"))

        assert list(response.context["cl"].result_list) == [employee]

    def test_change_page_shows_court_lists_and_no_password(self, admin_client, employee):
        response = admin_client.get(self.change_url(employee))

        assert response.status_code == 200
        prefixes = {formset.formset.prefix for formset in response.context["inline_admin_formsets"]}
        assert prefixes == {"courtroom_assignments", "role_assignments"}
        assert "password" not in response.context["adminform"].form.fields

    def test_change_saves_edits(self, admin_client, employee):
        data = {
            "mobile_number": EMPLOYEE_MOBILE,
            "name": "Reader",
            "email": "clerk@court.example",
            "is_active": "",
            **INLINES,
        }

        response = admin_client.post(self.change_url(employee), data)

        assert response.status_code == 302
        employee.refresh_from_db()
        assert employee.name == "Reader"
        assert not employee.is_active
        assert employee.is_employee
        assert employee.check_password(PASSWORD)

    def test_citizen_not_reachable_from_employee_pages(self, admin_client):
        citizen = User.objects.create_user(CITIZEN_MOBILE)

        response = admin_client.get(self.change_url(citizen))

        assert response.status_code == 302  # "doesn't exist" redirect to the admin index


class TestUserAdminCannotMarkEmployees:
    def test_is_employee_is_not_a_form_field(self, superuser):
        request = RequestFactory().get("/")
        request.user = superuser
        user_admin = site._registry[User]
        form = user_admin.get_form(request, obj=None)
        assert "is_employee" not in form.base_fields
        assert "is_employee" in user_admin.get_readonly_fields(request)

    @pytest.mark.parametrize(
        ("role", "status", "field"),
        [
            (Role.LITIGANT, RegistrationStatus.COMPLETE, "role"),
            ("", RegistrationStatus.PENDING_PROFILE, "registration_status"),
        ],
    )
    def test_making_an_employee_a_citizen_is_a_form_error(
        self, admin_client, employee, role, status, field
    ):
        data = {
            "mobile_number": EMPLOYEE_MOBILE,
            "name": "Bench Clerk",
            "email": "clerk@court.example",
            "role": role,
            "registration_status": status,
            "is_active": "on",
            **INLINES,
        }

        response = admin_client.post(reverse("admin:users_user_change", args=(employee.pk,)), data)

        assert response.status_code == 200
        assert field in response.context["adminform"].form.errors
        employee.refresh_from_db()
        assert employee.role is None
        assert employee.registration_status == RegistrationStatus.COMPLETE


def test_employee_is_a_proxy_on_the_user_table():
    assert Employee._meta.proxy
    assert Employee._meta.db_table == User._meta.db_table


class TestConvertToEmployee:
    def run(self, admin_client, *users):
        return admin_client.post(
            reverse("admin:users_user_changelist"),
            {"action": "convert_to_employee", "_selected_action": [user.pk for user in users]},
            follow=True,
        )

    def test_converts_a_staff_account(self, admin_client, superuser):
        staff = User.objects.create_user(CITIZEN_MOBILE, name="Old staff")

        self.run(admin_client, staff)

        staff.refresh_from_db()
        assert staff.is_employee
        assert staff.registration_status == RegistrationStatus.COMPLETE
        assert staff.updated_by == superuser

    def test_skips_a_citizen(self, admin_client):
        citizen = User.objects.create_user(CITIZEN_MOBILE, role=Role.LITIGANT)

        response = self.run(admin_client, citizen)

        citizen.refresh_from_db()
        assert not citizen.is_employee
        assert "citizen account(s) skipped" in response.content.decode()


class TestAssignmentPickers:
    url = reverse("admin:autocomplete")

    def search(self, admin_client, model_name):
        response = admin_client.get(
            self.url,
            {
                "app_label": "organizations",
                "model_name": model_name,
                "field_name": "user",
                "term": "+9198",
            },
        )
        return {row["id"] for row in response.json()["results"]}

    @pytest.mark.parametrize("model_name", ["courtroomassignment", "roleassignment"])
    def test_offer_active_employees_only(self, admin_client, employee, model_name):
        User.objects.create_user(CITIZEN_MOBILE)
        User.objects.create_employee("+919800000003", PASSWORD, name="Gone", is_active=False)

        assert self.search(admin_client, model_name) == {str(employee.pk)}


class TestIsEmployeeInResponses:
    def test_login_and_me(self, client, employee):
        response = client.post(
            reverse("session"),
            {"mobile_number": EMPLOYEE_MOBILE, "password": PASSWORD},
            content_type="application/json",
        )
        assert response.status_code == 200
        assert response.json()["is_employee"] is True
        assert client.get(reverse("user-me")).json()["is_employee"] is True

    def test_citizen_login(self, client, db):
        User.objects.create_user(CITIZEN_MOBILE, password=PASSWORD)
        response = client.post(
            reverse("session"),
            {"mobile_number": CITIZEN_MOBILE, "password": PASSWORD},
            content_type="application/json",
        )
        assert response.json()["is_employee"] is False


class TestTermsGate:
    """Employees are not asked for the citizen terms (spec 0042 #4, ``REG-06``)."""

    def login(self, client, mobile_number):
        response = client.post(
            reverse("session"),
            {"mobile_number": mobile_number, "password": PASSWORD},
            content_type="application/json",
        )
        assert response.status_code == 200
        return response.json()

    def test_employee_is_not_sent_to_terms(self, client, employee):
        assert employee.terms_version_accepted is None
        body = self.login(client, EMPLOYEE_MOBILE)
        assert (body["is_employee"], body["next"]) == (True, None)
        assert client.get(reverse("user-me")).json()["has_current_terms"] is False

    def test_new_terms_version_does_not_stop_an_employee(self, client, employee, settings):
        accept_current_terms(employee)
        settings.CURRENT_TERMS_VERSION += 1
        assert self.login(client, EMPLOYEE_MOBILE)["next"] is None

    def test_citizen_is_still_sent_to_terms(self, client, db):
        User.objects.create_user(
            CITIZEN_MOBILE,
            password=PASSWORD,
            role=Role.LITIGANT,
            registration_status=RegistrationStatus.COMPLETE,
        )
        assert self.login(client, CITIZEN_MOBILE)["next"] == "terms"

    def test_unconverted_staff_account_is_still_sent_to_terms(self, client, db):
        """Only the flag exempts: a staff account awaiting conversion is gated as before."""
        User.objects.create_user(
            CITIZEN_MOBILE, password=PASSWORD, registration_status=RegistrationStatus.COMPLETE
        )
        assert self.login(client, CITIZEN_MOBILE)["next"] == "terms"


class TestCourtEmployeeGate:
    """Court-only endpoints refuse a citizen as one, before any court lookup (``IsCourtEmployee``)."""

    @pytest.fixture
    def citizen(self, db):
        user = User.objects.create_user(
            CITIZEN_MOBILE, role=Role.LITIGANT, registration_status=RegistrationStatus.COMPLETE
        )
        accept_current_terms(user)
        return user

    def codes(self, user, name, **query):
        client = APIClient()
        client.force_authenticate(user)
        response = client.get(reverse(name), query)
        return response.status_code, [error["code"] for error in response.json()["errors"]]

    @pytest.mark.parametrize("name", ["scrutiny-list", "registration-list"])
    def test_scrutiny_and_registration_lists(self, citizen, employee, name):
        assert self.codes(citizen, name) == (403, ["E01016"])
        # Past the gate, the employee holds no scrutiny action anywhere.
        assert self.codes(employee, name) == (403, ["E09008"])

    def test_hearing_board(self, citizen, employee):
        court = "00000000-0000-0000-0000-000000000009"
        assert self.codes(citizen, "hearing-list", court=court) == (403, ["E01016"])
        # Past the gate, the employee is on no courtroom's list.
        assert self.codes(employee, "hearing-list", court=court) == (403, ["E10018"])
