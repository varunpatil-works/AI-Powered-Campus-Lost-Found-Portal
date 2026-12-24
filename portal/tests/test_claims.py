from django.test import override_settings
from django.urls import reverse

from portal.models import ClaimRequest, ItemReport, Notification, PotentialMatch
from portal.tests.helpers import IsolatedMediaTestCase, create_report, create_student


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ClaimWorkflowTests(IsolatedMediaTestCase):
    def setUp(self):
        self.lost_owner = create_student("claimant@mvjce.edu.in", first_name="Asha")
        self.found_owner = create_student("finder@mvjce.edu.in", first_name="Ravi")
        self.lost, _ = create_report(
            self.lost_owner,
            ItemReport.ReportType.LOST,
            name="Blue calculator",
        )
        self.found, _ = create_report(
            self.found_owner,
            ItemReport.ReportType.FOUND,
            name="Blue calculator found",
        )
        self.match = PotentialMatch.objects.create(
            lost_report=self.lost,
            found_report=self.found,
            image_similarity=0.91,
            score=0.88,
            matching_details=["Visual similarity: 91%"],
        )
        self.claim_path = reverse("submit_claim", args=[self.match.pk])
        self.proof = {
            "identifying_information": (
                "The serial number on the back ends with 8C42 and I can confirm "
                "the scratched corner on the left side."
            )
        }

    def test_only_lost_report_owner_can_submit_and_claim_does_not_return_item(self):
        self.client.force_login(self.found_owner)
        unauthorized = self.client.post(self.claim_path, self.proof)
        self.assertEqual(unauthorized.status_code, 404)
        self.assertFalse(ClaimRequest.objects.exists())

        self.client.force_login(self.lost_owner)
        response = self.client.post(self.claim_path, self.proof)
        self.assertRedirects(response, reverse("matches"))
        claim = ClaimRequest.objects.get(match=self.match)
        self.assertEqual(claim.claimant, self.lost_owner)
        self.assertEqual(claim.status, ClaimRequest.Status.PENDING)
        self.lost.refresh_from_db()
        self.found.refresh_from_db()
        self.assertNotEqual(self.lost.status, ItemReport.Status.RETURNED)
        self.assertNotEqual(self.found.status, ItemReport.Status.RETURNED)

    def test_only_staff_can_approve_and_approval_marks_both_reports_returned(self):
        self.client.force_login(self.lost_owner)
        self.client.post(self.claim_path, self.proof)
        claim = ClaimRequest.objects.get(match=self.match)
        review_path = reverse("review_claim", args=[claim.pk])
        denied = self.client.post(
            review_path,
            {"decision": ClaimRequest.Status.APPROVED},
        )
        self.assertEqual(denied.status_code, 302)
        claim.refresh_from_db()
        self.assertEqual(claim.status, ClaimRequest.Status.PENDING)

        staff = create_student("staff@mvjce.edu.in", staff=True)
        self.client.force_login(staff)
        approved = self.client.post(
            review_path,
            {
                "decision": ClaimRequest.Status.APPROVED,
                "admin_notes": "USN and private item detail confirmed.",
            },
        )
        self.assertRedirects(approved, reverse("staff_claims"))
        claim.refresh_from_db()
        self.match.refresh_from_db()
        self.lost.refresh_from_db()
        self.found.refresh_from_db()
        self.assertEqual(claim.status, ClaimRequest.Status.APPROVED)
        self.assertEqual(claim.reviewed_by, staff)
        self.assertEqual(self.match.status, PotentialMatch.Status.APPROVED)
        self.assertEqual(self.lost.status, ItemReport.Status.RETURNED)
        self.assertEqual(self.found.status, ItemReport.Status.RETURNED)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.lost_owner,
                claim=claim,
                email_status=Notification.DeliveryStatus.SENT,
            ).exists()
        )

    def test_rejection_does_not_mark_items_returned(self):
        self.client.force_login(self.lost_owner)
        self.client.post(self.claim_path, self.proof)
        claim = ClaimRequest.objects.get(match=self.match)
        staff = create_student("reviewer@mvjce.edu.in", staff=True)
        self.client.force_login(staff)
        response = self.client.post(
            reverse("review_claim", args=[claim.pk]),
            {"decision": ClaimRequest.Status.REJECTED},
        )
        self.assertRedirects(response, reverse("staff_claims"))
        self.lost.refresh_from_db()
        self.found.refresh_from_db()
        self.assertNotEqual(self.lost.status, ItemReport.Status.RETURNED)
        self.assertNotEqual(self.found.status, ItemReport.Status.RETURNED)
        self.assertEqual(
            ClaimRequest.objects.get(pk=claim.pk).status, ClaimRequest.Status.REJECTED
        )

    def test_second_claim_cannot_return_an_already_returned_report(self):
        self.lost.status = ItemReport.Status.RETURNED
        self.lost.save(update_fields=["status"])
        self.client.force_login(self.lost_owner)
        response = self.client.post(self.claim_path, self.proof)
        self.assertRedirects(response, reverse("matches"))
        self.assertFalse(ClaimRequest.objects.filter(match=self.match).exists())

        self.client.force_login(create_student("second-reviewer@mvjce.edu.in", staff=True))
        claim = ClaimRequest.objects.create(
            match=self.match,
            claimant=self.lost_owner,
            identifying_information=self.proof["identifying_information"],
        )
        self.match.status = PotentialMatch.Status.CLAIM_PENDING
        self.match.save(update_fields=["status"])
        response = self.client.post(
            reverse("review_claim", args=[claim.pk]),
            {"decision": ClaimRequest.Status.APPROVED},
        )
        self.assertRedirects(response, reverse("staff_claims"))
        claim.refresh_from_db()
        self.found.refresh_from_db()
        self.assertEqual(claim.status, ClaimRequest.Status.PENDING)
        self.assertNotEqual(self.found.status, ItemReport.Status.RETURNED)

    def test_student_cannot_access_staff_claim_dashboard(self):
        self.client.force_login(self.lost_owner)
        response = self.client.get(reverse("staff_claims"))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(response.url.startswith(reverse("staff_claims")))
