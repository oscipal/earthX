"""The two mails of `api`, through the SMTP relay and nowhere else (KLAERUNGEN B8, I15; plan §3.12, A8 = 1).

The only file of the platform that imports ``smtplib`` (`.importlinter`). One host from the configuration, port 587,
STARTTLS required and the certificate checked; the account at the relay is its own (S25), not Keycloak's. Two fixed
templates, no free text: the notice to the previous address after a change (F14) and the warning before a dormant
account is deleted (adr/0043 §7.3). The one value in them is the address of the platform; replies go to the contact
of the operator. The recipient is an address the IdP holds, never one from a request. A log line names the template and the outcome, never an address.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from earthx.identity.config import SMTP_PORT, SmtpConfig

LOGGER = logging.getLogger("earthx.identity.mailer")

TIMEOUT_S = 10.0

TEMPLATES: dict[str, tuple[str, str]] = {
    "email_changed": (
        "The email address of your account was changed",
        "The email address of your account at {platform} was changed. From now on, mail for the account goes to the "
        "new address.\n\nIf you did not change it, reply to this mail.\n",
    ),
    "dormant_warning": (
        "Your account will be deleted in 30 days",
        "Nobody has signed in to your account at {platform} for almost two years. The account and everything that "
        "belongs to it will be deleted in 30 days.\n\nTo keep the account, sign in once at {platform}.\n",
    ),
}


class MailError(Exception):
    """A mail did not go out; the message names the template and the step, never an address."""


class Mailer:
    def __init__(self, config: SmtpConfig, smtp_class: type[smtplib.SMTP] = smtplib.SMTP) -> None:
        if config.port != SMTP_PORT:
            raise MailError("the relay is reached on port 587 only")
        self._config = config
        self._smtp_class = smtp_class

    def message(self, template: str, recipient: str) -> EmailMessage:
        if template not in TEMPLATES:
            raise MailError("no such template")
        subject, body = TEMPLATES[template]
        message = EmailMessage()
        message["From"] = self._config.sender
        message["To"] = recipient
        message["Reply-To"] = self._config.reply_to
        message["Subject"] = subject
        message["Date"] = formatdate(usegmt=True)
        message["Message-ID"] = make_msgid(domain=self._config.sender.rpartition("@")[2])
        message["Auto-Submitted"] = "auto-generated"
        message.set_content(body.format(platform=self._config.platform_url))
        return message

    def send(self, template: str, recipient: str) -> None:
        """One mail, synchronous (`api` calls it in a thread). Raises :class:`MailError` on any failure."""
        try:
            message = self.message(template, recipient)
        except (ValueError, TypeError) as error:
            raise MailError(f"{template}: the message cannot be built ({type(error).__name__})") from None
        started = time.monotonic()
        outcome = "failed"
        try:
            with self._smtp_class(self._config.host, SMTP_PORT, timeout=TIMEOUT_S) as smtp:
                smtp.ehlo()
                if not smtp.has_extn("starttls"):
                    raise MailError(f"{template}: the relay offers no STARTTLS")
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
                smtp.login(self._config.user, self._config.password)
                smtp.send_message(message)
            outcome = "sent"
        except MailError:
            raise
        except (OSError, smtplib.SMTPException) as error:
            raise MailError(f"{template}: {type(error).__name__}") from None
        finally:
            LOGGER.info(
                "identity mail",
                extra={"template": template, "outcome": outcome,
                       "duration_ms": round((time.monotonic() - started) * 1000)},
            )
