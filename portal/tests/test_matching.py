import os
from unittest import skipUnless
from unittest.mock import patch

from django.test import TestCase, override_settings

from portal.models import (
    ImageEmbedding,
    ItemImage,
    ItemReport,
    Notification,
    PotentialMatch,
)
from portal.services import (
    EmbeddingUnavailable,
    _combined_score,
    cosine_similarity,
    notify_user,
    process_report_for_matches,
)
from portal.tests.helpers import (
    IsolatedMediaTestCase,
    create_report,
    create_student,
)


class SimilarityTests(IsolatedMediaTestCase):
    @override_settings(CAMPUSFIND_MATCHING_ENABLED=False)
    @patch("portal.services.generate_image_embedding")
    def test_free_demo_mode_disables_matching_without_generating_scores(
        self, generate_embedding
    ):
        owner = create_student("disabled-ai@mvjce.edu.in")
        report, image = create_report(
            owner,
            ItemReport.ReportType.LOST,
            name="Blue calculator",
        )
        result = process_report_for_matches(report)
        self.assertEqual(result["created"], 0)
        self.assertIn("disabled", result["error"])
        self.assertFalse(ImageEmbedding.objects.filter(image=image).exists())
        self.assertEqual(PotentialMatch.objects.count(), 0)
        generate_embedding.assert_not_called()

    def test_cosine_similarity_ranks_aligned_vectors_highest(self):
        aligned = cosine_similarity([1.0, 0.0], [0.99, 0.01])
        orthogonal = cosine_similarity([1.0, 0.0], [0.0, 1.0])
        self.assertGreater(aligned, orthogonal)
        self.assertAlmostEqual(aligned, 1.0, places=3)
        self.assertAlmostEqual(orthogonal, 0.0, places=6)

    def test_combined_rank_uses_real_visual_score_and_optional_metadata(self):
        from portal.models import ItemReport

        lost = ItemReport(
            name="Blue scientific calculator",
            category="electronics",
            description="Cracked blue corner and solar display",
            brand="Northstar",
            color="blue",
        )
        same_item = ItemReport(
            name="Blue calculator found",
            category="electronics",
            description="Solar calculator with a cracked blue corner",
            brand="Northstar",
            color="blue",
        )
        unrelated = ItemReport(
            name="Red notebook",
            category="books",
            description="Plain ruled paper notebook",
            brand="Other",
            color="red",
        )
        strong_score, details = _combined_score(lost, same_item, 0.88)
        lower_score, _ = _combined_score(lost, unrelated, 0.88)
        self.assertGreater(strong_score, lower_score)
        self.assertTrue(any("category" in detail.lower() for detail in details))
        self.assertGreaterEqual(strong_score, 0)
        self.assertLessEqual(strong_score, 1)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        CLIP_MODEL_ID="test/clip-model",
        CAMPUSFIND_MINIMUM_THRESHOLD=0.25,
        CAMPUSFIND_POSSIBLE_THRESHOLD=0.55,
        CAMPUSFIND_STRONG_THRESHOLD=0.8,
    )
    @patch("portal.services.generate_image_embedding", return_value=[0.99, 0.01])
    def test_real_embedding_result_is_persisted_ranked_and_notified_once(
        self, generate_embedding
    ):
        lost_owner = create_student("lost@mvjce.edu.in")
        found_owner = create_student("found@mvjce.edu.in")
        found, found_image = create_report(
            found_owner,
            ItemReport.ReportType.FOUND,
            name="Blue scientific calculator",
        )
        ImageEmbedding.objects.create(
            image=found_image,
            vector=[1.0, 0.0],
            model_id="test/clip-model",
            dimensions=2,
        )
        lost, lost_image = create_report(
            lost_owner,
            ItemReport.ReportType.LOST,
            name="Blue scientific calculator",
        )
        result = process_report_for_matches(lost)
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["error"], "")
        self.assertEqual(generate_embedding.call_count, 1)
        self.assertEqual(lost_image.embedding.dimensions, 2)

        match = PotentialMatch.objects.get(lost_report=lost, found_report=found)
        self.assertGreater(match.image_similarity, 0.99)
        self.assertGreater(match.score, 0.8)
        self.assertEqual(Notification.objects.filter(match=match).count(), 2)
        self.assertEqual(
            set(
                Notification.objects.filter(match=match).values_list(
                    "recipient_id", flat=True
                )
            ),
            {lost_owner.pk, found_owner.pk},
        )

        second_result = process_report_for_matches(lost)
        self.assertEqual(second_result["created"], 0)
        self.assertEqual(Notification.objects.filter(match=match).count(), 2)
        self.assertEqual(generate_embedding.call_count, 1)

    @override_settings(CLIP_MODEL_ID="test/clip-model")
    @patch(
        "portal.services.generate_image_embedding",
        side_effect=EmbeddingUnavailable("pretrained model unavailable"),
    )
    def test_embedding_failure_does_not_create_fabricated_match(self, _generate):
        found_owner = create_student("only-found@mvjce.edu.in")
        lost_owner = create_student("only-lost@mvjce.edu.in")
        found, _ = create_report(
            found_owner, ItemReport.ReportType.FOUND, name="Calculator"
        )
        lost, _ = create_report(
            lost_owner, ItemReport.ReportType.LOST, name="Calculator"
        )
        result = process_report_for_matches(lost)
        self.assertEqual(result["created"], 0)
        self.assertEqual(PotentialMatch.objects.count(), 0)
        self.assertEqual(result["error"], "pretrained model unavailable")

    @patch("portal.services.send_mail", side_effect=OSError("SMTP unavailable"))
    def test_notification_email_failure_is_logged_not_raised(self, _send_mail):
        user = create_student("email-failure@mvjce.edu.in")
        notification = notify_user(
            user,
            kind="report",
            title="A report update",
            message="A test notification.",
        )
        self.assertEqual(notification.email_status, Notification.DeliveryStatus.FAILED)
        self.assertEqual(notification.email_error, "OSError")


class LiveImageModelTests(TestCase):
    @skipUnless(
        os.getenv("RUN_LIVE_IMAGE_TESTS", "").casefold() == "true",
        "Set RUN_LIVE_IMAGE_TESTS=true to download/use pretrained CLIP.",
    )
    def test_live_clip_inference_has_normalized_non_random_vector(self):
        import tempfile
        from pathlib import Path

        from PIL import Image
        from django.conf import settings
        image_path = Path(tempfile.gettempdir()) / "campusfind-live-clip-test.png"
        Image.new("RGB", (224, 224), color=(30, 94, 160)).save(image_path)
        from portal.services import generate_image_embedding

        embedding = generate_image_embedding(image_path)
        self.assertEqual(len(embedding), 512)
        self.assertAlmostEqual(sum(value * value for value in embedding) ** 0.5, 1.0, places=4)
        self.assertEqual(settings.CLIP_MODEL_ID, "openai/clip-vit-base-patch32")
