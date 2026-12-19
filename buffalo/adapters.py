"""Allauth hooks: Google-only sign-in, with sign-up limited to allowed email domains."""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialLogin
from django.conf import settings
from django.http import HttpRequest


class AccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request: HttpRequest) -> bool:
        # No local (username and password) registration.
        return False


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def is_open_for_signup(self, request: HttpRequest, sociallogin: SocialLogin) -> bool:
        """A first sign-in creates an account only for a verified, allowed address."""
        allowed = set(settings.SIGNUP_EMAIL_DOMAINS)
        return any(
            address.verified and address.email.rpartition("@")[2].lower() in allowed
            for address in sociallogin.email_addresses
        )
