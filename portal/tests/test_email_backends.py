import json
from unittest.mock import patch
from urllib.error import HTTPError

from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMessage
from django.test import SimpleTestCase, override_settings

from portal.email_backends import BrevoEmailBackend


class BrevoEmailBackendTests(SimpleTestCase):
    @override_settings(BREVO_API_KEY="test-api-key", BREVO_API_TIMEOUT=10)
    @patch("portal.email_backends.urlopen")
    def test_sends_plain_text_email_through_brevo_api(self, mock_urlopen):
        response = mock_urlopen.return_value.__enter__.return_value
        response.status = 201
        message = EmailMessage(
            "Verify your account",
            "Open the verification link.",
            "CampusFind AI <sender@example.com>",
            ["student@example.com"],
        )

        sent = BrevoEmailBackend().send_messages([message])

        self.assertEqual(sent, 1)
        request = mock_urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(request.get_header("Api-key"), "test-api-key")
        payload = json.loads(request.data)
        self.assertEqual(
            payload["sender"],
            {
                "name": "CampusFind AI",
                "email": "sender@example.com",
            },
        )
        self.assertEqual(payload["to"], [{"email": "student@example.com"}])
        self.assertEqual(payload["textContent"], "Open the verification link.")
        self.assertEqual(
            payload["htmlContent"],
            "Open the verification link.",
        )

    @override_settings(BREVO_API_KEY="test-api-key", BREVO_API_TIMEOUT=10)
    @patch(
        "portal.email_backends.urlopen",
        side_effect=HTTPError(
            "https://api.brevo.com/v3/smtp/email", 401, "Unauthorized", None, None
        ),
    )
    def test_raises_a_safe_error_when_brevo_rejects_the_request(self, _mock_urlopen):
        message = EmailMessage(
            "Verify your account",
            "Open the verification link.",
            "sender@example.com",
            ["student@example.com"],
        )

        with self.assertRaisesRegex(OSError, "HTTP 401"):
            BrevoEmailBackend().send_messages([message])

    @override_settings(BREVO_API_KEY="")
    def test_requires_api_key(self):
        with self.assertRaises(ImproperlyConfigured):
            BrevoEmailBackend()
