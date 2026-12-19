"""Allauth hooks for this application."""

from typing import Any

from allauth.account.adapter import DefaultAccountAdapter
from django.conf import settings


class AccountAdapter(DefaultAccountAdapter):
    error_messages = {
        **DefaultAccountAdapter.error_messages,
        "username_password_mismatch": (
            f"Invalid username or password. Please try again or contact {settings.SUPPORT_EMAIL}."
        ),
    }

    def send_mail(self, template_prefix: str, email: str, context: dict[str, Any]) -> None:
        # The password reset email points people at support.
        context.setdefault("support_email", settings.SUPPORT_EMAIL)
        super().send_mail(template_prefix, email, context)
