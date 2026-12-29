from django.contrib.auth import views as auth_views
from django.urls import path

from portal import views

urlpatterns = [
    path("", views.home, name="home"),
    path("register/", views.register, name="register"),
    path(
        "verify-email/<uidb64>/<token>/",
        views.verify_email,
        name="verify_email",
    ),
    path(
        "resend-verification/",
        views.resend_verification,
        name="resend_verification",
    ),
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="portal/login.html"),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("profile/", views.profile, name="profile"),
    path("report/<str:report_type>/", views.create_report, name="create_report"),
    path("browse/<str:report_type>/", views.browse_reports, name="browse_reports"),
    path("reports/<int:report_id>/", views.report_detail, name="report_detail"),
    path("my-reports/", views.my_reports, name="my_reports"),
    path("matches/", views.matches, name="matches"),
    path("matches/<int:match_id>/review/", views.review_match, name="review_match"),
    path("matches/<int:match_id>/claim/", views.submit_claim, name="submit_claim"),
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/read-all/", views.mark_notifications_read, name="mark_notifications_read"),
    path("staff/", views.staff_dashboard, name="staff_dashboard"),
    path("staff/claims/", views.staff_claims, name="staff_claims"),
    path("staff/claims/<int:claim_id>/review/", views.review_claim, name="review_claim"),
    path("staff/reports/<int:report_id>/status/", views.staff_update_report, name="staff_update_report"),
]
