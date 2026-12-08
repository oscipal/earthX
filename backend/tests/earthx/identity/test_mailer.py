"""The two mails of I15 (Otto, 08.12.2026; M6-17b plan §3.12): the relay on port 587 with STARTTLS, nothing else."""

from __future__ import annotations

import logging
import smtplib
from typing import Any

import pytest

from earthx.identity.config import SmtpConfig
from earthx.identity.mailer import TEMPLATES, Mailer, MailError

CONFIG = SmtpConfig(
    host="relay.example.invalid",
    user="identity-user",
    password="smtp-password-fangwert",
    sender="noreply@example.invalid",
    reply_to="contact@example.invalid",
    platform_url="https://platform.example.invalid",
)
RECIPIENT = "fangwert@example.invalid"


class FakeSmtp:
    """Stands in for `smtplib.SMTP` and records what the mailer asks of it."""

    instances: list[FakeSmtp] = []
    offers_starttls = True
    fail_at: str | None = None

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.address = (host, port)
        self.timeout = timeout
        self.steps: list[tuple[str, Any]] = []
        FakeSmtp.instances.append(self)

    def __enter__(self) -> FakeSmtp:
        return self

    def __exit__(self, *exc: object) -> None:
        self.steps.append(("quit", None))

    def _step(self, name: str, value: Any = None) -> None:
        if name == self.fail_at:
            raise smtplib.SMTPAuthenticationError(535, b"refused for fangwert@example.invalid")
        self.steps.append((name, value))

    def ehlo(self) -> None:
        self._step("ehlo")

    def has_extn(self, name: str) -> bool:
        return name == "starttls" and self.offers_starttls

    def starttls(self, context: Any) -> None:
        self._step("starttls", context)

    def login(self, user: str, password: str) -> None:
        self._step("login", user)

    def send_message(self, message: Any) -> None:
        self._step("send", message)


@pytest.fixture(autouse=True)
def fresh_fake() -> None:
    FakeSmtp.instances = []
    FakeSmtp.offers_starttls = True
    FakeSmtp.fail_at = None


@pytest.mark.parametrize("template", sorted(TEMPLATES))
def test_a_mail_goes_to_the_relay_on_587_after_starttls(template: str) -> None:
    Mailer(CONFIG, smtp_class=FakeSmtp).send(template, RECIPIENT)
    (smtp,) = FakeSmtp.instances
    assert smtp.address == ("relay.example.invalid", 587) and smtp.timeout == 10.0
    names = [name for name, _ in smtp.steps]
    assert names == ["ehlo", "starttls", "ehlo", "login", "send", "quit"]
    context = dict(smtp.steps)["starttls"]
    assert context.check_hostname and context.verify_mode.name == "CERT_REQUIRED"
    message = dict(smtp.steps)["send"]
    assert message["To"] == RECIPIENT and message["From"] == CONFIG.sender and message["Reply-To"] == CONFIG.reply_to
    assert message["Subject"] == TEMPLATES[template][0]
    assert message.get_content().strip() == TEMPLATES[template][1].format(platform=CONFIG.platform_url).strip()


def test_the_templates_are_fixed_and_carry_no_link_but_the_platform() -> None:
    assert sorted(TEMPLATES) == ["dormant_warning", "email_changed"]
    for subject, body in TEMPLATES.values():
        text = body.format(platform="PLATFORM")
        assert "http" not in text.replace("PLATFORM", "") and "{" not in subject


def test_without_starttls_nothing_is_sent() -> None:
    FakeSmtp.offers_starttls = False
    with pytest.raises(MailError, match="STARTTLS"):
        Mailer(CONFIG, smtp_class=FakeSmtp).send("email_changed", RECIPIENT)
    assert "send" not in [name for name, _ in FakeSmtp.instances[0].steps]


def test_no_other_template_and_no_other_port() -> None:
    with pytest.raises(MailError, match="template"):
        Mailer(CONFIG, smtp_class=FakeSmtp).send("free text", RECIPIENT)
    with pytest.raises(MailError, match="587"):
        Mailer(SmtpConfig(**{**vars(CONFIG), "port": 25}), smtp_class=FakeSmtp)
    assert FakeSmtp.instances == []


def test_a_failure_names_template_and_kind_never_an_address(caplog: pytest.LogCaptureFixture) -> None:
    FakeSmtp.fail_at = "login"
    with caplog.at_level(logging.INFO, logger="earthx.identity.mailer"), pytest.raises(MailError) as raised:
        Mailer(CONFIG, smtp_class=FakeSmtp).send("dormant_warning", RECIPIENT)
    assert str(raised.value) == "dormant_warning: SMTPAuthenticationError"
    (record,) = [record for record in caplog.records if record.name == "earthx.identity.mailer"]
    assert (record.template, record.outcome) == ("dormant_warning", "failed")
    assert "fangwert" not in str(vars(record)).lower()


def test_the_real_class_reaches_the_relay_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """With `smtplib.SMTP` itself the one connection is to (relay, 587): the test network guard refuses it there."""
    opened: list[tuple[str, int]] = []

    def refuse(self, host: str, port: int, *args: object) -> None:
        opened.append((host, port))
        raise OSError("no network in tests")

    monkeypatch.setattr(smtplib.SMTP, "connect", refuse)
    with pytest.raises(MailError, match="OSError"):
        Mailer(CONFIG).send("email_changed", RECIPIENT)
    assert opened == [("relay.example.invalid", 587)]


@pytest.mark.parametrize("recipient", ["fangwert@example.invalid\r\nBcc: other@example.invalid", "a@b\nc"])
def test_an_address_that_would_break_a_header_is_a_mail_error_before_any_connection(recipient: str) -> None:
    with pytest.raises(MailError, match="cannot be built") as raised:
        Mailer(CONFIG, smtp_class=FakeSmtp).send("email_changed", recipient)
    assert "fangwert" not in str(raised.value)
    assert FakeSmtp.instances == []
