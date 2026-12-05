import smtplib
import ssl
from email.message import EmailMessage
from gateway.config import SMTP_FROM, SMTP_HOST, SMTP_PORT, SITE_URL, SMTP_TLS, SMTP_USER, SMTP_PASSWORD


def send_reset_email(address: str, token: str) -> None:
    # The token travels in a URL fragment: browsers do not send fragments to servers/logs.
    link = f"{SITE_URL.rstrip('/')}/reset#token={token}"
    message = EmailMessage()
    message["Subject"] = "AI Arcade password reset"
    message["From"] = SMTP_FROM
    message["To"] = address
    message.set_content(f"Use this single-use link within 30 minutes:\n\n{link}\n")
    if SMTP_TLS == "ssl":
        connection = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=10, context=ssl.create_default_context())
    else:
        connection = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=3)
    with connection as smtp:
        if SMTP_TLS == "starttls":
            smtp.starttls(context=ssl.create_default_context())
        if SMTP_USER:
            if SMTP_TLS not in {"ssl", "starttls"}:
                raise RuntimeError("SMTP authentication requires TLS.")
            smtp.login(SMTP_USER, SMTP_PASSWORD)
        smtp.send_message(message)
