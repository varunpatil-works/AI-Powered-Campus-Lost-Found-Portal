import io
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image

from portal.models import ItemImage, ItemReport, StudentProfile

User = get_user_model()


class IsolatedMediaTestCase(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media_temp = tempfile.TemporaryDirectory(prefix="campusfind-tests-")
        cls._media_settings = override_settings(MEDIA_ROOT=cls._media_temp.name)
        cls._media_settings.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_settings.disable()
        cls._media_temp.cleanup()
        super().tearDownClass()


def create_student(email, *, first_name="Student", staff=False, verified=True):
    user = User.objects.create_user(
        username=email,
        email=email,
        first_name=first_name,
        password="Y3llow-Rocket!Password-917",
        is_staff=staff,
    )
    StudentProfile.objects.create(
        user=user,
        usn=f"USN{user.pk:03d}",
        department="Computer Science",
        year_of_study=3,
        email_verified_at=timezone.now() if verified else None,
    )
    return user


def make_png(name="photo.png", color=(22, 65, 120)):
    buffer = io.BytesIO()
    Image.new("RGB", (40, 40), color).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def create_report(owner, report_type, *, name, category="electronics", color="blue"):
    report = ItemReport.objects.create(
        owner=owner,
        report_type=report_type,
        name=name,
        category=category,
        description="A distinctive blue item with a small silver detail.",
        location="Central library",
        event_date=timezone.localdate(),
        color=color,
        brand="Northstar",
        identifying_details="Private serial ending in 42.",
    )
    image = ItemImage.objects.create(report=report, image=make_png())
    return report, image
