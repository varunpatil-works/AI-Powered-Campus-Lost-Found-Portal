from django.urls import reverse
from django.test import override_settings

from portal.models import ClaimRequest, ItemReport, PotentialMatch
from portal.tests.helpers import IsolatedMediaTestCase, create_report, create_student


class PageRenderingTests(IsolatedMediaTestCase):
    @override_settings(CAMPUSFIND_MATCHING_ENABLED=False)
    def test_free_demo_discloses_matching_is_disabled(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Search campus reports")
        self.assertContains(response, "disables image matching")

        student = create_student("demo-pages@mvjce.edu.in")
        self.client.force_login(student)
        response = self.client.get(reverse("create_report", args=["lost"]))
        self.assertContains(response, "AI image matching is disabled")
        response = self.client.get(reverse("matches"))
        self.assertContains(response, "AI matching is disabled on this free demo")

    @override_settings(SECURE_SSL_REDIRECT=True)
    def test_health_endpoint_returns_only_service_status_without_https_redirect(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_public_pages_render(self):
        routes = (
            "home",
            "login",
            "register",
            "password_reset",
            "browse_reports",
        )
        for route in routes[:-1]:
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)
        for report_type in ("lost", "found"):
            with self.subTest(report_type=report_type):
                response = self.client.get(
                    reverse("browse_reports", args=[report_type])
                )
                self.assertEqual(response.status_code, 200)

    def test_student_and_staff_pages_render(self):
        student = create_student("pages@mvjce.edu.in")
        self.client.force_login(student)
        student_routes = (
            "dashboard",
            "profile",
            "my_reports",
            "matches",
            "notifications",
            "create_report",
        )
        for route in student_routes[:-1]:
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 200)
        for report_type in ("lost", "found"):
            with self.subTest(report_type=report_type):
                response = self.client.get(
                    reverse("create_report", args=[report_type])
                )
                self.assertEqual(response.status_code, 200)

        lost, _ = create_report(student, ItemReport.ReportType.LOST, name="Lost ID")
        found_owner = create_student("found-pages@mvjce.edu.in")
        found, _ = create_report(
            found_owner, ItemReport.ReportType.FOUND, name="Found ID"
        )
        match = PotentialMatch.objects.create(
            lost_report=lost,
            found_report=found,
            image_similarity=0.9,
            score=0.84,
            matching_details=["Visual similarity: 90%"],
        )
        self.assertEqual(
            self.client.get(reverse("report_detail", args=[lost.pk])).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("submit_claim", args=[match.pk])).status_code,
            200,
        )
        ClaimRequest.objects.create(
            match=match,
            claimant=student,
            identifying_information="A private claim note of sufficient length.",
        )

        staff = create_student("staff-pages@mvjce.edu.in", staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("staff_dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("staff_claims")).status_code, 200)
