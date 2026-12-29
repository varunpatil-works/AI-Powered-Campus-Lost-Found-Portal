import io
import logging
import re
import uuid
from functools import lru_cache

from PIL import Image, ImageOps, UnidentifiedImageError
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.mail import send_mail
from django.utils import timezone

from portal.models import (
    ImageEmbedding,
    ItemImage,
    ItemReport,
    Notification,
    PotentialMatch,
    StudentProfile,
)

logger = logging.getLogger(__name__)
ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
MAX_IMAGE_DIMENSION = 8000


class ImageValidationError(ValueError):
    pass


class EmbeddingUnavailable(RuntimeError):
    pass


def sanitize_image_upload(upload):
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if upload.size > max_bytes:
        raise ImageValidationError(
            f"Each image must be no larger than {settings.MAX_UPLOAD_SIZE_MB} MB."
        )
    try:
        upload.seek(0)
        with Image.open(upload) as source:
            if source.format not in ALLOWED_IMAGE_FORMATS:
                raise ImageValidationError("Use a JPG, PNG, or WebP image.")
            if (
                source.width > MAX_IMAGE_DIMENSION
                or source.height > MAX_IMAGE_DIMENSION
                or source.width * source.height > 40_000_000
            ):
                raise ImageValidationError(
                    "Images must be at most 8000 pixels per side and 40 megapixels."
                )
            source.verify()
        upload.seek(0)
        with Image.open(upload) as source:
            safe_image = ImageOps.exif_transpose(source).convert("RGB")
            output = io.BytesIO()
            safe_image.save(output, format="JPEG", quality=90, optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ImageValidationError("This image could not be decoded safely.") from error
    safe_name = f"{uuid.uuid4().hex}.jpg"
    return ContentFile(output.getvalue(), name=safe_name)


@lru_cache(maxsize=1)
def _load_clip_model(model_id, cache_dir):
    try:
        from transformers import CLIPModel, CLIPProcessor

        processor = CLIPProcessor.from_pretrained(model_id, cache_dir=cache_dir)
        model = CLIPModel.from_pretrained(model_id, cache_dir=cache_dir)
        model.eval()
        return processor, model
    except Exception as error:
        logger.exception("Could not load configured pretrained CLIP model %s", model_id)
        raise EmbeddingUnavailable(
            f"Could not load pretrained image model '{model_id}'. Check internet access, "
            "the model name, and available disk space; no substitute scores were generated."
        ) from error


def generate_image_embedding(image_source):
    import numpy as np
    import torch

    model_id = settings.CLIP_MODEL_ID
    processor, model = _load_clip_model(model_id, settings.CLIP_CACHE_DIR)
    try:
        if hasattr(image_source, "read"):
            image_source.seek(0)
            source = Image.open(image_source)
        else:
            source = Image.open(image_source)
        with source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            inputs = processor(images=image, return_tensors="pt")
            with torch.inference_mode():
                features = model.get_image_features(**inputs)
                features = torch.nn.functional.normalize(features, p=2, dim=-1)
            vector = features.squeeze(0).cpu().numpy().astype(np.float32)
        if vector.ndim != 1 or not np.isfinite(vector).all():
            raise ValueError("The image model returned an invalid embedding.")
        return vector.tolist()
    except EmbeddingUnavailable:
        raise
    except Exception as error:
        logger.exception("Pretrained CLIP could not process an uploaded report image")
        raise EmbeddingUnavailable(
            "The pretrained image model could not process one of the uploaded photos."
        ) from error


def cosine_similarity(left, right):
    import numpy as np

    left_vector = np.asarray(left, dtype=np.float64)
    right_vector = np.asarray(right, dtype=np.float64)
    if left_vector.ndim != 1 or right_vector.ndim != 1:
        raise ValueError("Embeddings must be one-dimensional vectors.")
    if left_vector.shape != right_vector.shape:
        raise ValueError("Embedding dimensions do not match.")
    if not np.isfinite(left_vector).all() or not np.isfinite(right_vector).all():
        raise ValueError("Embeddings must contain only finite numbers.")
    left_norm = np.linalg.norm(left_vector)
    right_norm = np.linalg.norm(right_vector)
    if left_norm == 0 or right_norm == 0:
        raise ValueError("Embeddings must have non-zero magnitude.")
    return float(np.clip(np.dot(left_vector, right_vector) / (left_norm * right_norm), -1, 1))


def lexical_similarity(left, right):
    words_left = set(re.findall(r"[a-z0-9]+", left.casefold()))
    words_right = set(re.findall(r"[a-z0-9]+", right.casefold()))
    if not words_left or not words_right:
        return 0.0
    return len(words_left & words_right) / len(words_left | words_right)


def _combined_score(lost, found, image_similarity):
    details = [f"Visual similarity: {image_similarity:.0%}"]
    score = 0.70 * max(image_similarity, 0)
    if lost.category == found.category:
        score += 0.12
        details.append("Same item category")
    if lost.color and found.color and lost.color.casefold() == found.color.casefold():
        score += 0.08
        details.append("Same reported color")
    text_score = lexical_similarity(
        f"{lost.name} {lost.description} {lost.brand}",
        f"{found.name} {found.description} {found.brand}",
    )
    if text_score:
        score += 0.10 * text_score
        details.append("Description/name wording overlaps")
    return min(score, 1.0), details


def _ensure_embedding(image):
    try:
        existing = image.embedding
        if existing.model_id == settings.CLIP_MODEL_ID:
            return existing
        existing.delete()
    except ImageEmbedding.DoesNotExist:
        pass
    vector = generate_image_embedding(image.image.path)
    return ImageEmbedding.objects.create(
        image=image,
        vector=vector,
        model_id=settings.CLIP_MODEL_ID,
        dimensions=len(vector),
    )


def notify_user(user, *, kind, title, message, match=None, claim=None):
    notification, created = Notification.objects.get_or_create(
        recipient=user,
        kind=kind,
        match=match,
        claim=claim,
        defaults={"title": title, "message": message},
    )
    if not created or notification.email_status != Notification.DeliveryStatus.PENDING:
        return notification

    profile = getattr(user, "student_profile", None)
    if not user.email or not profile or not profile.email_verified_at:
        notification.email_status = Notification.DeliveryStatus.SKIPPED
        notification.email_error = "Recipient email is missing or not verified."
        notification.save(update_fields=["email_status", "email_error"])
        return notification

    try:
        sent = send_mail(
            title,
            f"{message}\n\nSign in to CampusFind AI to review this update.",
            settings.DEFAULT_FROM_EMAIL,
            [user.email],
            fail_silently=False,
        )
        if sent:
            notification.email_status = Notification.DeliveryStatus.SENT
            notification.sent_at = timezone.now()
        else:
            notification.email_status = Notification.DeliveryStatus.FAILED
            notification.email_error = "The configured email backend did not send the message."
    except Exception as error:
        logger.exception("Notification delivery failed for notification #%s", notification.pk)
        notification.email_status = Notification.DeliveryStatus.FAILED
        notification.email_error = type(error).__name__[:240]
    notification.save(update_fields=["email_status", "email_error", "sent_at"])
    return notification


def _send_match_notifications(match):
    title = "Possible match found for your reported item"
    message = (
        "CampusFind AI found a possible visual match for an item you reported. "
        "Similarity is only a suggestion; review the photos and details in your "
        "dashboard. It does not prove ownership."
    )
    recipients = {match.lost_report.owner_id, match.found_report.owner_id}
    for recipient_id in recipients:
        user = match.lost_report.owner if recipient_id == match.lost_report.owner_id else match.found_report.owner
        notify_user(
            user,
            kind=Notification.Kind.MATCH,
            title=title,
            message=message,
            match=match,
        )


def process_report_for_matches(report):
    """Persist real CLIP vectors and create ranked cross-type candidate matches."""
    if not settings.CAMPUSFIND_MATCHING_ENABLED:
        return {
            "created": 0,
            "error": (
                "AI matching is disabled for this low-memory demo deployment. "
                "No visual scores were generated."
            ),
        }
    images = list(report.images.all())
    report_vectors = []
    failed_images = []
    for image in images:
        try:
            embedding = _ensure_embedding(image)
            report_vectors.append(embedding.vector)
        except EmbeddingUnavailable as error:
            failed_images.append(str(error))
            break
        except Exception as error:
            logger.exception("Could not embed image #%s", image.pk)
            failed_images.append(f"Image #{image.pk} could not be processed ({type(error).__name__}).")

    if not report_vectors:
        return {"created": 0, "error": failed_images[0] if failed_images else "No usable photo was available."}

    other_type = (
        ItemReport.ReportType.FOUND
        if report.report_type == ItemReport.ReportType.LOST
        else ItemReport.ReportType.LOST
    )
    candidates = (
        ItemReport.objects.filter(
            report_type=other_type,
            status__in=[ItemReport.Status.OPEN, ItemReport.Status.MATCHED],
        )
        .exclude(pk=report.pk)
        .prefetch_related("images")
    )
    created_count = 0
    for candidate in candidates:
        candidate_vectors = []
        try:
            for candidate_image in candidate.images.all():
                candidate_vectors.append(_ensure_embedding(candidate_image).vector)
        except EmbeddingUnavailable as error:
            failed_images.append(str(error))
            break
        except Exception:
            logger.exception("Could not embed candidate report #%s", candidate.pk)
            continue
        if not candidate_vectors:
            continue

        best_similarity = max(
            cosine_similarity(left, right)
            for left in report_vectors
            for right in candidate_vectors
        )
        lost = report if report.report_type == ItemReport.ReportType.LOST else candidate
        found = candidate if report.report_type == ItemReport.ReportType.LOST else report
        score, details = _combined_score(lost, found, best_similarity)
        if score < settings.CAMPUSFIND_MINIMUM_THRESHOLD:
            continue
        match, created = PotentialMatch.objects.update_or_create(
            lost_report=lost,
            found_report=found,
            defaults={
                "image_similarity": best_similarity,
                "score": score,
                "matching_details": details,
            },
        )
        if created:
            created_count += 1
            lost.status = ItemReport.Status.MATCHED
            found.status = ItemReport.Status.MATCHED
            lost.save(update_fields=["status", "updated_at"])
            found.save(update_fields=["status", "updated_at"])
        if created and score >= settings.CAMPUSFIND_POSSIBLE_THRESHOLD:
            _send_match_notifications(match)
    return {
        "created": created_count,
        "error": failed_images[0] if failed_images else "",
    }
