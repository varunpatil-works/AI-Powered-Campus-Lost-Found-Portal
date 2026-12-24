from django.contrib import admin

from portal.models import (
    ClaimRequest,
    ImageEmbedding,
    ItemImage,
    ItemReport,
    Notification,
    PotentialMatch,
    StudentProfile,
)


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = ("usn", "user", "department", "year_of_study", "email_verified_at")
    search_fields = ("usn", "user__email", "user__first_name", "user__last_name")
    list_filter = ("department", "year_of_study")


class ItemImageInline(admin.TabularInline):
    model = ItemImage
    extra = 0
    readonly_fields = ("created_at",)


@admin.register(ItemReport)
class ItemReportAdmin(admin.ModelAdmin):
    list_display = ("name", "report_type", "category", "status", "owner", "event_date")
    list_filter = ("report_type", "category", "status", "event_date")
    search_fields = ("name", "description", "location", "owner__email")
    readonly_fields = ("status", "created_at", "updated_at")
    inlines = [ItemImageInline]


@admin.register(ImageEmbedding)
class ImageEmbeddingAdmin(admin.ModelAdmin):
    list_display = ("image", "model_id", "dimensions", "generated_at")
    readonly_fields = ("image", "vector", "model_id", "dimensions", "generated_at")


@admin.register(PotentialMatch)
class PotentialMatchAdmin(admin.ModelAdmin):
    list_display = ("lost_report", "found_report", "score", "status", "created_at")
    list_filter = ("status", "created_at")
    search_fields = ("lost_report__name", "found_report__name")
    readonly_fields = (
        "image_similarity",
        "score",
        "matching_details",
        "status",
        "created_at",
    )


@admin.register(ClaimRequest)
class ClaimRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "match", "claimant", "status", "created_at", "reviewed_by")
    list_filter = ("status", "created_at")
    search_fields = ("claimant__email", "identifying_information")
    readonly_fields = (
        "match",
        "claimant",
        "identifying_information",
        "status",
        "reviewed_by",
        "admin_notes",
        "created_at",
        "reviewed_at",
    )


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "recipient", "kind", "email_status", "is_read", "created_at")
    list_filter = ("kind", "email_status", "is_read", "created_at")
    search_fields = ("title", "recipient__email")
    readonly_fields = ("email_error", "sent_at", "created_at")
