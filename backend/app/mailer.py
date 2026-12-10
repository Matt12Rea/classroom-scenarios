"""Sending email. Used for one thing: delivering a temporary password, after IT support
resets one, straight to the account's own address.

Why by email: whoever is shown a temporary password can sign in as that account. A
student's account opens their conversations, and an instructor's opens their students'.
So the password goes only to the person it belongs to. The person who pressed Reset
never sees it, and it isn't kept anywhere: not in the response, the audit log or the
server log.

MAIL_BACKEND picks how mail goes out:

* "smtp"    – through SMTP_HOST (the default whenever SMTP_HOST is set).
* "console" – written to the server log instead of sent. Development only: anyone who
              can read the server log would see the password, so it's refused when
              APP_ENV=production.
* "memory"  – kept in OUTBOX for the tests.
* "none"    – no email (the default when SMTP_HOST isn't set). IT password resets are
              turned off, because there is no way to give the password only to its owner.
"""
import logging
import smtplib
import ssl
from email.message import EmailMessage

from . import config

log = logging.getLogger("aicss")

OUTBOX: list[EmailMessage] = []          # the "memory" backend, for the tests


class MailError(Exception):
    """The email couldn't be sent. The message is safe to show to staff."""


def backend() -> str:
    b = config.MAIL_BACKEND
    if b == "console" and config.IS_PROD:
        return "none"
    return b if b in ("smtp", "console", "memory") else "none"


def available() -> bool:
    return backend() != "none"


def unavailable_reason() -> str:
    if config.MAIL_BACKEND == "console" and config.IS_PROD:
        return ("Email is set to MAIL_BACKEND=console, which isn't allowed on a production site because the "
                "password would be written to the server log. Set SMTP_HOST (see DEPLOY.md).")
    return ("The site can't send email yet, so it has no way to give a temporary password only to the person "
            "it belongs to. Set SMTP_HOST and MAIL_FROM on the server (see DEPLOY.md).")


def send(to: str, subject: str, body: str) -> None:
    b = backend()
    if b == "none":
        raise MailError(unavailable_reason())
    msg = EmailMessage()
    msg["From"] = config.MAIL_FROM
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if b == "memory":
        OUTBOX.append(msg)
        return
    if b == "console":
        log.warning("MAIL_BACKEND=console (development only), email not sent:\nTo: %s\nSubject: %s\n\n%s",
                    to, subject, body)
        return
    try:
        if config.SMTP_SSL:
            server = smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=config.SMTP_TIMEOUT,
                                      context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=config.SMTP_TIMEOUT)
        with server:
            if not config.SMTP_SSL and config.SMTP_STARTTLS:
                server.starttls(context=ssl.create_default_context())
            if config.SMTP_USER:
                server.login(config.SMTP_USER, config.SMTP_PASSWORD)
            server.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        # Never log the message itself: it holds the password.
        log.error("Sending email to %s failed: %s", to, type(e).__name__)
        raise MailError("The email couldn't be sent, so the password wasn't changed. Try again in a few "
                        "minutes. If it keeps failing, check the site's email settings (SMTP_HOST).") from e


def temporary_password_email(name: str, password: str) -> tuple[str, str]:
    first = (name or "").split(" ")[0] or "there"
    site = config.PUBLIC_URL or "the Scenarium site"
    subject = "Your Scenarium temporary password"
    body = (
        f"Hello {first},\n\n"
        f"IT support reset your Scenarium password, and you've been signed out everywhere.\n\n"
        f"Your temporary password is:\n\n    {password}\n\n"
        f"Sign in at {site} with your email address and this password. You'll then choose a new "
        f"password of your own before you can do anything else.\n\n"
        f"Nobody else has been shown this password, including the person who reset it. Don't share it.\n\n"
        f"If you didn't ask for this, contact IT support.\n"
    )
    return subject, body
