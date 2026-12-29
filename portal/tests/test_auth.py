import re
from urllib.parse import urlparse

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from portal.forms import StudentRegistrationForm
from portal.tests.helpers import create_student


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    COLLEGE_EMAIL_DOMAIN="mvjce.edu.in",
)
class RegistrationFlowTests(TestCase):
    def setUp(self):
        mail.outbox.clear()
        cache.clear()

    def valid_registration(self):
        return {
            "full_name": "Asha Rao",
            "email": "asha@mvjce.edu.in",
            "usn": "1MV23CS101",
            "department": "Computer Science",
            "year_of_study": "3",
            "password1": "Y3llow-Rocket!Password-917",
            "password2": "Y3llow-Rocket!Password-917",
        }

    def test_registration_hashes_password_and_verification_activates_user(self):
        response = self.client.post(reverse("register"), self.valid_registration())
        self.assertRedirects(response, reverse("login"))
        user = self._get_registered_user()
        self.assertFalse(user.is_active)
        self.assertTrue(user.check_password("Y3llow-Rocket!Password-917"))
        self.assertNotEqual(user.password, "Y3llow-Rocket!Password-917")
        self.assertEqual(len(mail.outbox), 1)

        link = re.search(r"https?://testserver(/[^\s]+)", mail.outbox[0].body)
        self.assertIsNotNone(link)
        verify_path = urlparse(link.group(1)).path
        self.client.get(verify_path)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNotNone(user.student_profile.email_verified_at)

        login_response = self.client.post(
            reverse("login"),
            {
                "username": user.email,
                "password": "Y3llow-Rocket!Password-917",
            },
        )
        self.assertRedirects(login_response, reverse("dashboard"))

    def test_college_domain_is_configurable_and_enforced_when_set(self):
        form_data = self.valid_registration()
        form_data["email"] = "student@outside.example"
        form = StudentRegistrationForm(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertIn("college email", str(form.errors).lower())

    def test_unverified_account_cannot_authenticate(self):
        user = create_student("waiting@mvjce.edu.in", verified=False)
        user.is_active = False
        user.save(update_fields=["is_active"])
        response = self.client.post(
            reverse("login"),
            {"username": user.email, "password": "Y3llow-Rocket!Password-917"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unverified_account_can_request_a_fresh_verification_link(self):
        user = create_student("waiting@mvjce.edu.in", verified=False)
        user.is_active = False
        user.save(update_fields=["is_active"])

        response = self.client.post(
            reverse("resend_verification"),
            {"email": user.email},
        )

        self.assertRedirects(response, reverse("resend_verification"))
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"https?://testserver(/[^\s]+)", mail.outbox[0].body)
        self.assertIsNotNone(link)
        self.client.get(urlparse(link.group(1)).path)
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNotNone(user.student_profile.email_verified_at)

    def test_resend_verification_does_not_disclose_unknown_accounts(self):
        response = self.client.post(
            reverse("resend_verification"),
            {"email": "missing@mvjce.edu.in"},
            follow=True,
        )

        self.assertRedirects(
            response,
            reverse("resend_verification"),
            status_code=302,
            target_status_code=200,
        )
        self.assertEqual(len(mail.outbox), 0)
        self.assertContains(response, "If an unverified account exists")

    def test_resend_verification_is_throttled(self):
        user = create_student("waiting@mvjce.edu.in", verified=False)
        user.is_active = False
        user.save(update_fields=["is_active"])

        for _ in range(2):
            self.client.post(
                reverse("resend_verification"),
                {"email": user.email},
            )

        self.assertEqual(len(mail.outbox), 1)

    def test_password_reset_flow_changes_the_hashed_password(self):
        user = create_student("reset@mvjce.edu.in")
        response = self.client.post(
            reverse("password_reset"),
            {"email": user.email},
        )
        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"https?://testserver(/[^\s]+)", mail.outbox[0].body)
        self.assertIsNotNone(link)
        response = self.client.get(urlparse(link.group(1)).path, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["validlink"])
        response = self.client.post(
            response.request["PATH_INFO"],
            {
                "new_password1": "Purple-Mountain!Password-583",
                "new_password2": "Purple-Mountain!Password-583",
            },
        )
        self.assertRedirects(response, reverse("password_reset_complete"))
        user.refresh_from_db()
        self.assertTrue(user.check_password("Purple-Mountain!Password-583"))

    def _get_registered_user(self):
        from django.contrib.auth import get_user_model

        return get_user_model().objects.get(email="asha@mvjce.edu.in")
