"""
The digest e-mail as an optional feature: any SMTP server, with Gmail as
a preset (app password, SSL on port 465).

Credentials: the password comes from the environment variable named in
the settings, else from the OS credential store entry
`LiteratureScout / email:<username>` (see `llm.keys`). Never a file.
Rendering is `digest_render`; this module only sends.
"""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from . import digest_render
from .llm.keys import key_source, resolve_key

Log = Callable[[str], None]
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")

PRESETS: dict[str, dict[str, Any]] = {
    "gmail": {"host": "smtp.gmail.com", "port": 465, "security": "ssl"},
    "outlook": {"host": "smtp.office365.com", "port": 587, "security": "starttls"},
    "smtp": {},
}


class EmailError(Exception):
    """Sending failed; the message is for the log and the page."""


@dataclass
class EmailSettings:
    enabled: bool = False
    provider: str = "gmail"  # gmail | outlook | smtp
    host: str = "smtp.gmail.com"
    port: int = 465
    security: str = "ssl"  # ssl | starttls | none
    username: str = ""  # the E-mail address: signs in, and the From address unless from_address is set
    from_address: str = ""  # config file only: a mail server whose sign-in name is not an address, or another sender
    password_env: str = "GMAIL_APP_PASSWORD"  # NAME of the env var; else the credential store
    recipients: list[str] = field(default_factory=list)  # empty = the username
    daily: bool = True  # before 2026-11-29 a second switch; `enabled` alone decides now (each digest with papers)
    name: str = "LiteratureScout"
    timeout_seconds: int = 60

    def __post_init__(self) -> None:
        self.port = int(self.port)
        if self.security not in ("ssl", "starttls", "none"):
            raise ValueError(f"email.security must be ssl, starttls or none, not {self.security!r}")
        if isinstance(self.recipients, str):
            self.recipients = [a.strip() for a in self.recipients.split(",") if a.strip()]

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> EmailSettings:
        data = dict(data or {})
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in known})

    @property
    def key_provider(self) -> str:
        return f"email:{self.username}" if self.username else "email"

    @property
    def sender(self) -> str:
        return self.from_address or self.username

    @property
    def to(self) -> list[str]:
        return self.recipients or ([self.username] if self.username else [])

    def password_status(self):
        return key_source(self.password_env, self.key_provider)

    def missing(self) -> list[str]:
        """What stops sending, in words for the page."""
        out = []
        if not self.username:
            out.append("the e-mail address")
        if not self.host:
            out.append("the mail server")
        if not resolve_key(self.password_env, self.key_provider):
            out.append("the app password" if self.provider == "gmail" else "the password")
        if not self.to:
            out.append("a recipient")
        return out


# ------------------------------------------------------------------ send --
def send_message(settings: EmailSettings, subject: str, text: str, html: str | None = None, to: list[str] | None = None, smtp_factory=None) -> list[str]:
    """Send one message. Returns the recipients. `smtp_factory(host, port,
    security, timeout)` is injectable in tests."""
    missing = settings.missing()
    if missing:
        raise EmailError("E-mail is not set up: missing " + ", ".join(missing) + ".")
    password = resolve_key(settings.password_env, settings.key_provider)
    recipients = to or settings.to
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.sender
    msg["To"] = ", ".join(recipients)
    msg.set_content(text)
    if html:
        msg.add_alternative(f"<html><body>{html}</body></html>", subtype="html")
    factory = smtp_factory or _smtp
    try:
        with factory(settings.host, settings.port, settings.security, settings.timeout_seconds) as s:
            s.login(settings.username, password)
            s.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        raise EmailError("The mail server refused the login. For Gmail, use an app password, not the account password.") from e
    except (smtplib.SMTPException, OSError) as e:
        raise EmailError(f"Could not send: {str(e)[:200]}") from e
    return recipients


def _smtp(host: str, port: int, security: str, timeout: int):
    if security == "ssl":
        return smtplib.SMTP_SSL(host, port, timeout=timeout, context=ssl.create_default_context())
    s = smtplib.SMTP(host, port, timeout=timeout)
    if security == "starttls":
        s.starttls(context=ssl.create_default_context())
    return s


def make_sender(settings: EmailSettings, log: Log = lambda s: None, smtp_factory=None) -> Callable[[str, str, str], None]:
    """The `send(subject, text, html)` callable `digest_render.build_and_send` takes."""

    def send(subject: str, text: str, html: str) -> None:
        to = send_message(settings, subject, text, html, smtp_factory=smtp_factory)
        log(f"[email] sent to {', '.join(to)}")

    return send


def send_digest(settings: EmailSettings, digests_dir: Path, end: date | None = None, days: int = 1, skip_empty: bool = True, log: Log = lambda s: None, smtp_factory=None) -> dict | None:
    """Build the digest mail for the window and send it. None when skipped."""
    if not settings.enabled:
        log("[email] off in Settings; not sent.")
        return None
    return digest_render.build_and_send(digests_dir, make_sender(settings, log, smtp_factory), end=end, days=days, skip_empty=skip_empty, log=log)


def error_text(e: BaseException) -> str:
    """A send failure as one short sentence for the run report and the page."""
    msg = (str(e) or type(e).__name__).strip()[:240]
    return msg[:1].upper() + msg[1:]


def outcome(settings: EmailSettings, sent: dict | None, error: BaseException | None = None) -> dict | None:
    """What the run report keeps of one digest mail: `{"sent", "recipients",
    "error"}`; None when nothing was sent and nothing failed (e-mail off, an
    empty digest)."""
    if error is not None:
        return {"sent": False, "recipients": len(settings.to), "error": error_text(error)}
    if sent is None:
        return None
    return {"sent": True, "recipients": len(settings.to), "error": None}


def preview(digests_dir: Path, end: date | None = None, days: int = 1, name: str = "LiteratureScout") -> dict:
    """The mail as it would go out: subject, text, html, counts."""
    return digest_render.build(digests_dir, end, days, name)


def send_test(settings: EmailSettings, smtp_factory=None) -> list[str]:
    return send_message(
        settings,
        f"{settings.name}: test message",
        "This is a test from the LiteratureScout app. If you can read it, the e-mail settings work.",
        "<p>This is a test from the <b>LiteratureScout</b> app. If you can read it, the e-mail settings work.</p>",
        smtp_factory=smtp_factory,
    )
