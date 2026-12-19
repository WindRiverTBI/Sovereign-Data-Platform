"""Sign-in, tribe access requests, and tribe-scoped permissions."""

from typing import Any

import pytest
from django.conf import settings as django_settings
from django.contrib.auth.models import User
from django.test import Client
from django.urls import NoReverseMatch, reverse
from pytest_django.fixtures import Settings

from buffalo.models import Animal, Lab, Tribe, TribeAccessRequest, TribeMembership

pytestmark = pytest.mark.django_db

needs_fake_login = pytest.mark.skipif(
    not django_settings.FAKE_SOCIAL_LOGIN,
    reason="needs DJANGO_DEBUG and DJANGO_FAKE_SOCIAL_LOGIN (as in docker-compose)",
)


def social_sign_in(client: Client, email: str, *, uid: int = 1, verified: bool = True) -> Any:
    """Signs in through the dummy provider, which stands in for Google."""
    start = client.post(reverse("dummy_login"))
    data = {"id": uid, "email": email, "email_verified": "on" if verified else ""}
    return client.post(start["Location"], data, follow=True)


@pytest.fixture
def signup_domains(settings: Settings) -> None:
    settings.SIGNUP_EMAIL_DOMAINS = ["example.org"]


def test_no_password_sign_in_or_registration() -> None:
    for name in ("account_signup", "account_reset_password", "account_change_password"):
        with pytest.raises(NoReverseMatch):
            reverse(name)


def test_admin_login_goes_to_sign_in(client: Client) -> None:
    response = client.get("/admin/login/?next=/admin/")
    assert response["Location"] == f"{reverse('account_login')}?next=/admin/"


@needs_fake_login
def test_sign_in_page_offers_providers_only(client: Client) -> None:
    response = client.get(reverse("account_login"))
    assert "Sign in with Dummy" in response.text
    assert 'name="password"' not in response.text


@needs_fake_login
def test_allowed_domain_signs_up_then_requests_access(client: Client, signup_domains: None) -> None:
    response = social_sign_in(client, "new.person@Example.org")
    assert response.redirect_chain[-1][0] == reverse("buffalo:request_access")
    assert User.objects.filter(email__iexact="new.person@example.org").exists()


@needs_fake_login
@pytest.mark.parametrize(
    ("email", "verified"), [("someone@elsewhere.com", True), ("someone@example.org", False)]
)
def test_other_or_unverified_addresses_cannot_sign_up(
    client: Client, signup_domains: None, email: str, verified: bool
) -> None:
    response = social_sign_in(client, email, verified=verified)
    assert "No account for that address" in response.text
    assert not User.objects.exclude(username__in=["reader"]).exists()
    assert "_auth_user_id" not in client.session


@needs_fake_login
def test_existing_member_signs_in_by_email(client: Client, reader: User) -> None:
    # Existing users need no allowed domain: their Google email matches the account.
    response = social_sign_in(client, reader.email)
    assert response.redirect_chain[-1][0] == reverse("buffalo:index")
    assert client.session["_auth_user_id"] == str(reader.pk)


def test_user_without_tribe_is_sent_to_request_access(client: Client) -> None:
    client.force_login(User.objects.create_user("newcomer"))
    response = client.get(reverse("buffalo:index"))
    assert response["Location"] == reverse("buffalo:request_access")
    # Partial (htmx) requests are refused rather than redirected.
    response = client.get(reverse("buffalo:animal_table"), headers={"HX-Request": "true"})
    assert response.status_code == 403


def test_request_access(client: Client, shoshone: Tribe) -> None:
    user = User.objects.create_user("newcomer")
    client.force_login(user)
    url = reverse("buffalo:request_access")
    assert client.post(url, {"tribe": shoshone.pk}).status_code == 302
    request = TribeAccessRequest.objects.get(user=user)
    assert request.tribe == shoshone
    assert request.status == TribeAccessRequest.Status.PENDING
    assert not TribeMembership.objects.filter(user=user).exists()
    response = client.get(url)
    assert "Waiting for approval" in response.text
    # A tribe already requested is not offered again.
    assert f'value="{shoshone.pk}"' not in response.text


def test_members_skip_request_access(reader_client: Client) -> None:
    response = reader_client.get(reverse("buffalo:request_access"))
    assert response["Location"] == reverse("buffalo:index")


@pytest.mark.parametrize("action", ["approve", "decline"])
def test_admin_decides_requests(
    admin_client: Client, admin_user: User, shoshone: Tribe, action: str
) -> None:
    user = User.objects.create_user("newcomer")
    request = TribeAccessRequest.objects.create(user=user, tribe=shoshone)
    url = reverse("admin:buffalo_tribeaccessrequest_changelist")
    admin_client.post(url, {"action": action, "_selected_action": [request.pk]})
    request.refresh_from_db()
    assert request.decided_by == admin_user
    if action == "approve":
        assert request.status == TribeAccessRequest.Status.APPROVED
        membership = TribeMembership.objects.get(user=user, tribe=shoshone)
        assert not membership.can_edit
        assert not membership.can_export
    else:
        assert request.status == TribeAccessRequest.Status.DECLINED
        assert not TribeMembership.objects.filter(user=user).exists()


def test_pages_require_login(client: Client) -> None:
    response = client.get(reverse("buffalo:index"))
    assert response.status_code == 302
    assert response["Location"] == f"{reverse('account_login')}?next=/"


def test_reader_sees_animals_but_no_entry_forms(reader_client: Client, cow: Animal) -> None:
    response = reader_client.get(reverse("buffalo:index"))
    assert "BUF-001" in response.text
    assert 'id="entry-panel"' not in response.text


def test_reader_cannot_edit(reader_client: Client, cow: Animal) -> None:
    url = reverse("buffalo:animal_edit", args=[cow.pk])
    assert reader_client.get(url).status_code == 403
    assert reader_client.post(url, {"comments": "x"}).status_code == 403


def test_edit_rights_are_per_tribe(editor_client: Client, arapahoe_cow: Animal) -> None:
    # The original app let an editor of any tribe edit every tribe they could read.
    url = reverse("buffalo:animal_edit", args=[arapahoe_cow.pk])
    assert editor_client.post(url, {"comments": "x"}).status_code == 403


def test_other_tribes_animals_are_invisible(reader_client: Client, arapahoe_cow: Animal) -> None:
    url = reverse("buffalo:animal_detail", args=[arapahoe_cow.pk])
    assert reader_client.get(url).status_code == 404


def test_reader_cannot_add_lookups(reader_client: Client) -> None:
    # The original lookup "add" endpoints had no permission check at all.
    url = reverse("buffalo:lookup_add", args=["lab"]) + "?target=id_lab"
    assert reader_client.post(url, {"name": "New Lab"}).status_code == 403
    assert not Lab.objects.filter(name="New Lab").exists()
