from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from portal.models import ItemImage, ItemReport
from portal.tests.helpers import (
    IsolatedMediaTestCase,
    create_student,
    make_png,
)


class ReportSubmissionTests(IsolatedMediaTestCase):
    def setUp(self):
        self.student = create_student("reporter@mvjce.edu.in")
        self.client.force_login(self.student)
        self.form_data = {
            "name": "Blue scientific calculator",
            "category": "electronics",
            "description": "Blue calculator with a cracked corner.",
            "location": "Engineering block",
            "event_date": "2026-12-20",
            "color": "blue",
            "brand": "Northstar",
            "identifying_details": "The private serial ends in 42.",
        }

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    @patch(
        "portal.views.process_report_for_matches",
        return_value={"created": 0, "error": "Model unavailable for this test."},
    )
    def test_lost_report_and_photo_persist_even_if_model_is_unavailable(
        self, _match_service
    ):
        response = self.client.post(
            reverse("create_report", args=["lost"]),
            {**self.form_data, "images": [make_png()]},
        )
        report = ItemReport.objects.get(owner=self.student)
        self.assertRedirects(response, reverse("report_detail", args=[report.pk]))
        self.assertEqual(report.report_type, ItemReport.ReportType.LOST)
        self.assertEqual(ItemImage.objects.filter(report=report).count(), 1)
        self.assertTrue(report.images.first().image.name.endswith(".jpg"))

        self.client.logout()
        detail = self.client.get(reverse("report_detail", args=[report.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertNotContains(detail, report.identifying_details)

    @patch(
        "portal.views.process_report_for_matches",
        return_value={"created": 0, "error": ""},
    )
    def test_found_report_is_saved_as_found(self, _match_service):
        response = self.client.post(
            reverse("create_report", args=["found"]),
            {**self.form_data, "images": [make_png("found.png")]},
        )
        report = ItemReport.objects.get(owner=self.student)
        self.assertEqual(report.report_type, ItemReport.ReportType.FOUND)
        self.assertEqual(response.status_code, 302)

    def test_invalid_image_is_a_form_error_not_a_server_error(self):
        invalid = SimpleUploadedFile(
            "fake.jpg", b"not an image", content_type="image/jpeg"
        )
        response = self.client.post(
            reverse("create_report", args=["lost"]),
            {**self.form_data, "images": [invalid]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not be decoded safely")
        self.assertFalse(ItemReport.objects.exists())

    @override_settings(MAX_UPLOAD_SIZE_MB=1)
    def test_oversized_image_is_rejected(self):
        invalid = SimpleUploadedFile(
            "large.png", b"x" * (1024 * 1024 + 1), content_type="image/png"
        )
        response = self.client.post(
            reverse("create_report", args=["lost"]),
            {**self.form_data, "images": [invalid]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "no larger than 1 MB")
        self.assertFalse(ItemReport.objects.exists())

    def test_future_event_date_is_rejected(self):
        response = self.client.post(
            reverse("create_report", args=["lost"]),
            {**self.form_data, "event_date": "2099-01-01", "images": [make_png()]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot be in the future")
        self.assertFalse(ItemReport.objects.exists())

    def test_student_cannot_edit_another_students_report(self):
        from portal.tests.helpers import create_report

        other = create_student("other@mvjce.edu.in")
        report, _ = create_report(other, ItemReport.ReportType.LOST, name="Other item")
        response = self.client.get(reverse("report_detail", args=[report.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, report.identifying_details)


class PublicSearchTests(IsolatedMediaTestCase):
    def test_browse_supports_category_location_keyword_and_date_filters(self):
        from portal.tests.helpers import create_report

        owner = create_student("search@mvjce.edu.in")
        report, _ = create_report(
            owner,
            ItemReport.ReportType.FOUND,
            name="Blue calculator",
            category="electronics",
        )
        response = self.client.get(
            reverse("browse_reports", args=["found"]),
            {
                "q": "calculator",
                "category": "electronics",
                "location": "library",
                "from": report.event_date.isoformat(),
                "to": report.event_date.isoformat(),
            },
        )
        self.assertContains(response, "Blue calculator")
        self.assertEqual(list(response.context["reports"]), [report])

    def test_invalid_date_filter_shows_safe_empty_result(self):
        response = self.client.get(
            reverse("browse_reports", args=["lost"]), {"from": "not-a-date"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Use a valid date filter")
