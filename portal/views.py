import logging
from datetime import date

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from portal.forms import (
    ClaimRequestForm,
    ItemReportForm,
    ResendVerificationForm,
    StudentRegistrationForm,
)
from portal.models import (
    ClaimRequest,
    ItemImage,
    ItemReport,
    Notification,
    PotentialMatch,
    StudentProfile,
)
from portal.services import process_report_for_matches

logger = logging.getLogger(__name__)
User = get_user_model()
_VERIFICATION_RESEND_COOLDOWN_SECONDS = 300


def _send_verification_email(request, user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    verify_url = request.build_absolute_uri(f"/verify-email/{uid}/{token}/")
    send_mail(
        "Verify your CampusFind AI account",
        f"Welcome to CampusFind AI. Verify your college email: {verify_url}",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )


def home(request):
    context = {
        "matching_enabled": settings.CAMPUSFIND_MATCHING_ENABLED,
        "lost_count": ItemReport.objects.filter(
            report_type=ItemReport.ReportType.LOST, status=ItemReport.Status.OPEN
        ).count(),
        "found_count": ItemReport.objects.filter(
            report_type=ItemReport.ReportType.FOUND, status=ItemReport.Status.OPEN
        ).count(),
        "returned_count": ItemReport.objects.filter(
            status=ItemReport.Status.RETURNED
        ).count(),
        "recent_reports": ItemReport.objects.filter(
            status__in=[ItemReport.Status.OPEN, ItemReport.Status.MATCHED]
        ).prefetch_related("images")[:4],
    }
    return render(request, "portal/home.html", context)


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = StudentRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            full_name = form.cleaned_data["full_name"].strip().split(maxsplit=1)
            user = User.objects.create_user(
                username=form.cleaned_data["email"],
                email=form.cleaned_data["email"],
                first_name=full_name[0],
                last_name=full_name[1] if len(full_name) > 1 else "",
                password=form.cleaned_data["password1"],
                is_active=False,
            )
            StudentProfile.objects.create(
                user=user,
                usn=form.cleaned_data["usn"],
                department=form.cleaned_data["department"].strip(),
                year_of_study=int(form.cleaned_data["year_of_study"]),
            )
        try:
            _send_verification_email(request, user)
            messages.success(
                request,
                "Account created. Check your college email (or the development console) to verify it.",
            )
        except Exception:
            logger.exception("Could not send verification email for user #%s", user.pk)
            messages.warning(
                request,
                "Your account was created, but the verification email could not be sent. "
                "Ask a staff member to check the email configuration.",
            )
        return redirect("login")
    return render(request, "portal/register.html", {"form": form})


def resend_verification(request):
    form = ResendVerificationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        user = User.objects.filter(email__iexact=email, is_active=False).first()
        if (
            user
            and hasattr(user, "student_profile")
            and not user.student_profile.email_verified_at
            and cache.add(
                f"verification-resend:{user.pk}",
                True,
                timeout=_VERIFICATION_RESEND_COOLDOWN_SECONDS,
            )
        ):
            try:
                _send_verification_email(request, user)
            except (OSError, TimeoutError, ValueError):
                logger.exception(
                    "Could not resend verification email for user #%s", user.pk
                )
        messages.success(
            request,
            "If an unverified account exists for that email, a verification link has been sent.",
        )
        return redirect("resend_verification")
    return render(request, "portal/resend_verification.html", {"form": form})


def verify_email(request, uidb64, token):
    try:
        user_id = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=user_id, is_active=False)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None
    if user and default_token_generator.check_token(user, token):
        profile = get_object_or_404(StudentProfile, user=user)
        profile.email_verified_at = timezone.now()
        profile.save(update_fields=["email_verified_at"])
        user.is_active = True
        user.save(update_fields=["is_active"])
        messages.success(request, "Email verified. You can now sign in.")
        return redirect("login")
    messages.error(request, "This verification link is invalid or has expired.")
    return redirect("register")


@login_required
def dashboard(request):
    if not hasattr(request.user, "student_profile"):
        raise Http404("Student profile not found.")
    reports = ItemReport.objects.filter(owner=request.user)
    matches_for_user = PotentialMatch.objects.filter(
        Q(lost_report__owner=request.user) | Q(found_report__owner=request.user)
    )
    context = {
        "lost_count": reports.filter(report_type=ItemReport.ReportType.LOST).count(),
        "found_count": reports.filter(report_type=ItemReport.ReportType.FOUND).count(),
        "match_count": matches_for_user.exclude(
            status=PotentialMatch.Status.REJECTED
        ).count(),
        "unread_count": Notification.objects.filter(
            recipient=request.user, is_read=False
        ).count(),
        "recent_reports": reports.prefetch_related("images")[:5],
        "recent_matches": matches_for_user.select_related(
            "lost_report", "found_report"
        )[:5],
    }
    return render(request, "portal/dashboard.html", context)


@login_required
def profile(request):
    return render(
        request,
        "portal/profile.html",
        {"profile": get_object_or_404(StudentProfile, user=request.user)},
    )


@login_required
def create_report(request, report_type):
    if report_type not in ItemReport.ReportType.values:
        raise Http404("Unknown report type.")
    form = ItemReportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            report = form.save(commit=False)
            report.report_type = report_type
            report.owner = request.user
            report.save()
            for image_file in form.cleaned_data["images"]:
                ItemImage.objects.create(report=report, image=image_file)
        messages.success(request, "Your report was saved.")
        try:
            outcome = process_report_for_matches(report)
        except Exception:
            logger.exception("Unexpected matching failure for report #%s", report.pk)
            outcome = {
                "created": 0,
                "error": "The image matching service encountered an unexpected error.",
            }
        if outcome["error"]:
            messages.warning(
                request,
                "Report saved, but AI matching is unavailable: "
                f"{outcome['error']} No fabricated match scores were used.",
            )
        elif outcome["created"]:
            messages.info(
                request,
                f"AI review found {outcome['created']} potential match(es). "
                "Similarity does not prove ownership.",
            )
        else:
            messages.info(
                request,
                "AI reviewed the available reports. No potential match met the configured threshold yet.",
            )
        return redirect("report_detail", report_id=report.pk)
    return render(
        request,
        "portal/report_form.html",
        {
            "form": form,
            "report_type": report_type,
            "is_lost": report_type == ItemReport.ReportType.LOST,
            "max_upload_size": settings.MAX_UPLOAD_SIZE_MB,
            "matching_enabled": settings.CAMPUSFIND_MATCHING_ENABLED,
        },
    )


def _filtered_reports(report_type, params):
    reports = ItemReport.objects.filter(
        report_type=report_type,
        status__in=[ItemReport.Status.OPEN, ItemReport.Status.MATCHED],
    ).prefetch_related("images")
    query = params.get("q", "").strip()
    if query:
        reports = reports.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(location__icontains=query)
            | Q(color__icontains=query)
            | Q(brand__icontains=query)
        )
    category = params.get("category", "")
    if category in dict(ItemReport.CATEGORY_CHOICES):
        reports = reports.filter(category=category)
    location = params.get("location", "").strip()
    if location:
        reports = reports.filter(location__icontains=location)
    date_from = params.get("from", "")
    date_to = params.get("to", "")
    try:
        if date_from:
            reports = reports.filter(event_date__gte=date.fromisoformat(date_from))
        if date_to:
            reports = reports.filter(event_date__lte=date.fromisoformat(date_to))
    except ValueError:
        return reports.none(), "Use a valid date filter."
    status = params.get("status", "")
    if status in {ItemReport.Status.OPEN, ItemReport.Status.MATCHED}:
        reports = reports.filter(status=status)
    return reports, ""


def browse_reports(request, report_type):
    if report_type not in ItemReport.ReportType.values:
        raise Http404("Unknown report type.")
    reports, filter_error = _filtered_reports(report_type, request.GET)
    if filter_error:
        messages.error(request, filter_error)
    return render(
        request,
        "portal/browse.html",
        {
            "reports": reports,
            "report_type": report_type,
            "categories": ItemReport.CATEGORY_CHOICES,
            "filters": request.GET,
        },
    )


def report_detail(request, report_id):
    report = get_object_or_404(
        ItemReport.objects.prefetch_related("images"),
        pk=report_id,
        status__in=ItemReport.Status.values,
    )
    match_query = Q(lost_report=report) | Q(found_report=report)
    if request.user.is_authenticated:
        visible_matches = PotentialMatch.objects.filter(match_query).filter(
            Q(lost_report__owner=request.user) | Q(found_report__owner=request.user)
        )
    else:
        visible_matches = PotentialMatch.objects.none()
    return render(
        request,
        "portal/report_detail.html",
        {
            "report": report,
            "matches": visible_matches.select_related("lost_report", "found_report"),
        },
    )


@login_required
def my_reports(request):
    reports = ItemReport.objects.filter(owner=request.user).prefetch_related("images")
    return render(request, "portal/my_reports.html", {"reports": reports})


@login_required
def matches(request):
    matches_for_user = (
        PotentialMatch.objects.filter(
            Q(lost_report__owner=request.user) | Q(found_report__owner=request.user)
        )
        .exclude(status=PotentialMatch.Status.REJECTED)
        .select_related("lost_report", "found_report")
        .prefetch_related("lost_report__images", "found_report__images")
    )
    return render(request, "portal/matches.html", {"matches": matches_for_user})


@login_required
def review_match(request, match_id):
    match = get_object_or_404(
        PotentialMatch.objects.select_related("lost_report", "found_report"),
        pk=match_id,
    )
    if request.user.pk not in (match.lost_report.owner_id, match.found_report.owner_id):
        raise Http404("Match not found.")
    if request.method == "POST" and match.status == PotentialMatch.Status.NEW:
        match.status = PotentialMatch.Status.REVIEWED
        match.save(update_fields=["status", "updated_at"])
        messages.success(
            request, "Match marked as reviewed. AI similarity does not prove ownership."
        )
    return redirect("matches")


@login_required
def submit_claim(request, match_id):
    match = get_object_or_404(
        PotentialMatch.objects.select_related("lost_report", "found_report"),
        pk=match_id,
        lost_report__owner=request.user,
    )
    if match.status in {
        PotentialMatch.Status.APPROVED,
        PotentialMatch.Status.REJECTED,
    }:
        messages.info(request, "This match is no longer accepting claims.")
        return redirect("matches")
    if any(
        report.status in {ItemReport.Status.RETURNED, ItemReport.Status.CLOSED}
        for report in (match.lost_report, match.found_report)
    ):
        messages.info(request, "This item is no longer accepting ownership claims.")
        return redirect("matches")
    form = ClaimRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if match.claims.filter(status=ClaimRequest.Status.PENDING).exists():
            messages.info(request, "A claim for this match is already awaiting staff review.")
            return redirect("matches")
        ClaimRequest.objects.create(
            match=match,
            claimant=request.user,
            identifying_information=form.cleaned_data["identifying_information"],
        )
        match.status = PotentialMatch.Status.CLAIM_PENDING
        match.save(update_fields=["status", "updated_at"])
        messages.success(request, "Your private claim was submitted for staff verification.")
        return redirect("matches")
    return render(request, "portal/claim_form.html", {"form": form, "match": match})


@login_required
def notifications(request):
    rows = Notification.objects.filter(recipient=request.user)
    rows.filter(is_read=False).update(is_read=True)
    return render(request, "portal/notifications.html", {"notifications": rows})


@login_required
def mark_notifications_read(request):
    if request.method != "POST":
        return HttpResponseBadRequest("POST required.")
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
    return redirect("notifications")


def _is_staff(user):
    return user.is_authenticated and user.is_staff


@user_passes_test(_is_staff)
def staff_dashboard(request):
    context = {
        "lost_count": ItemReport.objects.filter(
            report_type=ItemReport.ReportType.LOST
        ).count(),
        "found_count": ItemReport.objects.filter(
            report_type=ItemReport.ReportType.FOUND
        ).count(),
        "match_count": PotentialMatch.objects.count(),
        "pending_claims": ClaimRequest.objects.filter(
            status=ClaimRequest.Status.PENDING
        ).count(),
        "returned_count": ItemReport.objects.filter(
            status=ItemReport.Status.RETURNED
        ).count(),
        "recent_matches": PotentialMatch.objects.select_related(
            "lost_report", "found_report"
        )[:8],
        "recent_notifications": Notification.objects.select_related("recipient")[:8],
        "all_reports": ItemReport.objects.select_related("owner").prefetch_related(
            "images"
        ),
    }
    return render(request, "portal/staff_dashboard.html", context)


@user_passes_test(_is_staff)
def staff_claims(request):
    claims = ClaimRequest.objects.select_related(
        "claimant",
        "match__lost_report",
        "match__found_report",
    )
    return render(request, "portal/staff_claims.html", {"claims": claims})


@user_passes_test(_is_staff)
def review_claim(request, claim_id):
    if request.method != "POST":
        return HttpResponseBadRequest("POST required.")
    decision = request.POST.get("decision")
    if decision not in (ClaimRequest.Status.APPROVED, ClaimRequest.Status.REJECTED):
        return HttpResponseBadRequest("Unknown claim decision.")

    with transaction.atomic():
        claim = get_object_or_404(
            ClaimRequest.objects.select_for_update().select_related(
                "match__lost_report", "match__found_report", "claimant"
            ),
            pk=claim_id,
        )
        if claim.status != ClaimRequest.Status.PENDING:
            messages.info(request, "This claim has already been reviewed.")
            return redirect("staff_claims")
        match = claim.match
        if decision == ClaimRequest.Status.APPROVED:
            report_ids = [match.lost_report_id, match.found_report_id]
            reports = ItemReport.objects.select_for_update().filter(pk__in=report_ids)
            if reports.filter(status=ItemReport.Status.RETURNED).exists():
                messages.error(
                    request,
                    "At least one item was already returned through another approved claim.",
                )
                return redirect("staff_claims")
            other_approved_claim = ClaimRequest.objects.filter(
                status=ClaimRequest.Status.APPROVED
            ).filter(
                Q(match__lost_report_id__in=report_ids)
                | Q(match__found_report_id__in=report_ids)
            )
            if other_approved_claim.exists():
                messages.error(
                    request,
                    "Another claim for one of these reports has already been approved.",
                )
                return redirect("staff_claims")
        claim.status = decision
        claim.reviewed_by = request.user
        claim.reviewed_at = timezone.now()
        claim.admin_notes = request.POST.get("admin_notes", "").strip()[:1000]
        claim.save(
            update_fields=[
                "status",
                "reviewed_by",
                "reviewed_at",
                "admin_notes",
            ]
        )
        match.status = (
            PotentialMatch.Status.APPROVED
            if decision == ClaimRequest.Status.APPROVED
            else PotentialMatch.Status.REJECTED
        )
        match.save(update_fields=["status", "updated_at"])
        if decision == ClaimRequest.Status.APPROVED:
            ItemReport.objects.filter(
                pk__in=[match.lost_report_id, match.found_report_id]
            ).update(status=ItemReport.Status.RETURNED, updated_at=timezone.now())

    approved = decision == ClaimRequest.Status.APPROVED
    notify_title = (
        "Your item claim was approved"
        if approved
        else "Your item claim was not approved"
    )
    notify_message = (
        "Staff approved your claim. The found item is now marked as returned."
        if approved
        else "Staff reviewed your claim. Please contact the college help desk if you need assistance."
    )
    from portal.services import notify_user

    notify_user(
        claim.claimant,
        kind=Notification.Kind.CLAIM,
        title=notify_title,
        message=notify_message,
        match=match,
        claim=claim,
    )
    messages.success(
        request,
        "Claim approved; both reports are marked returned."
        if approved
        else "Claim rejected; item status was not changed to returned.",
    )
    return redirect("staff_claims")


@user_passes_test(_is_staff)
def staff_update_report(request, report_id):
    report = get_object_or_404(ItemReport, pk=report_id)
    if request.method != "POST":
        return HttpResponseBadRequest("POST required.")
    status = request.POST.get("status")
    if status not in {
        ItemReport.Status.OPEN,
        ItemReport.Status.MATCHED,
        ItemReport.Status.CLOSED,
    }:
        return HttpResponseBadRequest("Unknown report status.")
    if report.status == ItemReport.Status.RETURNED:
        messages.error(request, "Returned reports cannot be reopened from this screen.")
        return redirect("staff_dashboard")
    report.status = status
    report.save(update_fields=["status", "updated_at"])
    messages.success(request, f"Report status updated to {report.get_status_display()}.")
    return redirect("staff_dashboard")
