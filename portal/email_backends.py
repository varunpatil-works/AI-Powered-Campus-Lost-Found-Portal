import base64
import html
import json
import logging
from email.mime.base import MIMEBase
from email.utils import parseaddr
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)
_BREVO_EMAIL_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoEmailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, **kwargs):
        super().__init__(fail_silently=fail_silently)
        self.api_key = settings.BREVO_API_KEY
        self.timeout = settings.BREVO_API_TIMEOUT
        if not self.api_key:
            raise ImproperlyConfigured("BREVO_API_KEY is required for Brevo email.")

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages or ():
            if not message.recipients():
                continue
            try:
                self._send(message)
            except (HTTPError, URLError, TimeoutError, OSError, ValueError):
                if not self.fail_silently:
                    raise
                logger.exception("Brevo transactional email request failed.")
            else:
                sent += 1
        return sent

    def _send(self, message):
        payload = self._payload(message)
        request = Request(
            _BREVO_EMAIL_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "accept": "application/json",
                "api-key": self.api_key,
                "content-type": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                if not 200 <= response.status < 300:
                    raise OSError(
                        f"Brevo transactional email request failed with HTTP "
                        f"{response.status}."
                    )
        except HTTPError as error:
            raise OSError(
                f"Brevo transactional email request failed with HTTP {error.code}."
            ) from error

    @classmethod
    def _payload(cls, message):
        payload = {
            "sender": cls._address(message.from_email),
            "to": [cls._address(address) for address in message.to],
            "subject": message.subject,
            "textContent": message.body,
            "htmlContent": cls._html_content(message),
        }
        if message.cc:
            payload["cc"] = [cls._address(address) for address in message.cc]
        if message.bcc:
            payload["bcc"] = [cls._address(address) for address in message.bcc]
        if message.reply_to:
            payload["replyTo"] = cls._address(message.reply_to[0])
        if message.extra_headers:
            payload["headers"] = message.extra_headers
        attachments = cls._attachments(message.attachments)
        if attachments:
            payload["attachment"] = attachments
        return payload

    @staticmethod
    def _address(address):
        name, email_address = parseaddr(address)
        if not email_address:
            raise ValueError("Brevo requires valid email addresses.")
        contact = {"email": email_address}
        if name:
            contact["name"] = name
        return contact

    @staticmethod
    def _html_content(message):
        for alternative in getattr(message, "alternatives", ()):
            if alternative.mimetype == "text/html":
                return str(alternative.content)
        return html.escape(message.body).replace("\r\n", "\n").replace("\n", "<br>\n")

    @staticmethod
    def _attachments(attachments):
        encoded = []
        for attachment in attachments:
            if isinstance(attachment, MIMEBase):
                filename = attachment.get_filename()
                content = attachment.get_payload(decode=True) or b""
            else:
                filename, content, _mimetype = attachment
            if isinstance(content, str):
                content = content.encode("utf-8")
            encoded.append(
                {
                    "name": filename,
                    "content": base64.b64encode(content).decode("ascii"),
                }
            )
        return encoded
