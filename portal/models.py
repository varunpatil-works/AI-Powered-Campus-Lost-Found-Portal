from django.conf import settings
from django.db import models
from django.utils import timezone


class StudentProfile(models.Model):
    YEAR_CHOICES = [(year, f"Year {year}") for year in range(1, 6)]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    usn = models.CharField(max_length=20, unique=True)
    department = models.CharField(max_length=80)
    year_of_study = models.PositiveSmallIntegerField(choices=YEAR_CHOICES)
    email_verified_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.usn} ({self.user.get_full_name() or self.user.email})"


class ItemReport(models.Model):
    class ReportType(models.TextChoices):
        LOST = "lost", "Lost"
        FOUND = "found", "Found"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        MATCHED = "matched", "Potential match"
        RETURNED = "returned", "Returned"
        CLOSED = "closed", "Closed"

    CATEGORY_CHOICES = [
        ("id-card", "ID card"),
        ("electronics", "Electronics"),
        ("wallet", "Wallet or purse"),
        ("keys", "Keys"),
        ("bottle", "Bottle"),
        ("books", "Books or stationery"),
        ("clothing", "Clothing or accessories"),
        ("bag", "Bag"),
        ("other", "Other"),
    ]

    report_type = models.CharField(max_length=8, choices=ReportType.choices)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="item_reports",
    )
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=24, choices=CATEGORY_CHOICES)
    description = models.TextField(max_length=1500)
    location = models.CharField(max_length=160)
    event_date = models.DateField()
    color = models.CharField(max_length=60, blank=True)
    brand = models.CharField(max_length=80, blank=True)
    identifying_details = models.TextField(
        max_length=1000,
        blank=True,
        help_text="Keep distinctive proof private; do not include it in public details.",
    )
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["report_type", "status", "category"]),
            models.Index(fields=["event_date", "location"]),
        ]

    def __str__(self):
        return f"{self.get_report_type_display()}: {self.name}"


def report_image_upload_to(instance, filename):
    return f"reports/{instance.report_id}/{timezone.now():%Y/%m}/{filename}"


class ItemImage(models.Model):
    report = models.ForeignKey(
        ItemReport, on_delete=models.CASCADE, related_name="images"
    )
    image = models.ImageField(upload_to=report_image_upload_to)
    created_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Image for report #{self.report_id}"


class ImageEmbedding(models.Model):
    image = models.OneToOneField(
        ItemImage, on_delete=models.CASCADE, related_name="embedding"
    )
    vector = models.JSONField()
    model_id = models.CharField(max_length=160)
    dimensions = models.PositiveSmallIntegerField()
    generated_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.model_id} embedding for image #{self.image_id}"


class PotentialMatch(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "Needs review"
        REVIEWED = "reviewed", "Reviewed"
        CLAIM_PENDING = "claim_pending", "Claim pending"
        APPROVED = "approved", "Claim approved"
        REJECTED = "rejected", "Claim rejected"

    lost_report = models.ForeignKey(
        ItemReport, on_delete=models.CASCADE, related_name="lost_matches"
    )
    found_report = models.ForeignKey(
        ItemReport, on_delete=models.CASCADE, related_name="found_matches"
    )
    image_similarity = models.FloatField()
    score = models.FloatField(db_index=True)
    matching_details = models.JSONField(default=list)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.NEW, db_index=True
    )
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-score", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["lost_report", "found_report"], name="unique_lost_found_match"
            )
        ]
        indexes = [models.Index(fields=["status", "-score"])]

    @property
    def confidence_label(self):
        from django.conf import settings

        if self.score >= settings.CAMPUSFIND_STRONG_THRESHOLD:
            return "Strong potential match"
        if self.score >= settings.CAMPUSFIND_POSSIBLE_THRESHOLD:
            return "Possible match"
        return "Low-confidence match"

    @property
    def score_percentage(self):
        return round(self.score * 100)

    @property
    def confidence_style(self):
        from django.conf import settings

        if self.score >= settings.CAMPUSFIND_STRONG_THRESHOLD:
            return "badge-teal"
        if self.score >= settings.CAMPUSFIND_POSSIBLE_THRESHOLD:
            return "badge-amber"
        return "badge-muted"

    def __str__(self):
        return f"{self.lost_report.name} ↔ {self.found_report.name} ({self.score:.2f})"


class ClaimRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    match = models.ForeignKey(
        PotentialMatch, on_delete=models.CASCADE, related_name="claims"
    )
    claimant = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="claims"
    )
    identifying_information = models.TextField(max_length=2000)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="reviewed_claims",
        null=True,
        blank=True,
    )
    admin_notes = models.TextField(max_length=1000, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Claim #{self.pk} for match #{self.match_id}"


class Notification(models.Model):
    class Kind(models.TextChoices):
        MATCH = "match", "Potential match"
        CLAIM = "claim", "Claim update"
        REPORT = "report", "Report update"

    class DeliveryStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Email not available"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    title = models.CharField(max_length=160)
    message = models.TextField(max_length=1000)
    match = models.ForeignKey(
        PotentialMatch,
        on_delete=models.CASCADE,
        related_name="notifications",
        null=True,
        blank=True,
    )
    claim = models.ForeignKey(
        ClaimRequest,
        on_delete=models.CASCADE,
        related_name="notifications",
        null=True,
        blank=True,
    )
    email_status = models.CharField(
        max_length=10,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.PENDING,
    )
    email_error = models.CharField(max_length=240, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["recipient", "-created_at"])]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "kind", "match"],
                condition=models.Q(match__isnull=False, claim__isnull=True),
                name="unique_match_notification_per_recipient",
            ),
            models.UniqueConstraint(
                fields=["recipient", "kind", "claim"],
                condition=models.Q(claim__isnull=False),
                name="unique_claim_notification_per_recipient",
            ),
        ]

    def __str__(self):
        return f"{self.title} → user #{self.recipient_id}"
