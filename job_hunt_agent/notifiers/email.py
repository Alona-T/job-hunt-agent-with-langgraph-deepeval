"""Optional plain-text email digest over SMTP (for example a Gmail app password)."""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from ..config import Settings
from ..models import Analysis
from .digest import format_digest


class EmailNotifier:
    name = "email"

    def __init__(self, settings: Settings):
        self.s = settings

    def build(self, analyses: list[Analysis]) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = f"Job digest: {len(analyses)} new jobs"
        msg["From"] = self.s.smtp_user
        msg["To"] = self.s.digest_to
        msg.set_content(format_digest(analyses))
        return msg

    def send(self, analyses: list[Analysis]) -> None:
        with smtplib.SMTP(self.s.smtp_host, self.s.smtp_port, timeout=30) as smtp:
            smtp.starttls()
            smtp.login(self.s.smtp_user, self.s.smtp_password)
            smtp.send_message(self.build(analyses))
