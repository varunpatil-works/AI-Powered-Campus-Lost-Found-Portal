# CampusFind AI

**AI-powered lost & found for MVJ College of Engineering.** CampusFind AI gives students one place to report lost or found belongings, search existing reports, review visual-match suggestions, and request a staff-verified return.

## What is implemented

- Django student registration, Django password hashing, login/logout, college-email verification, password reset, and private student profiles.
- Lost and found reports with multiple validated photographs, category/color/location/date filters, and private verification notes.
- Real pretrained OpenAI CLIP image embeddings, normalized and persisted per photo. Candidate reports are ranked with cosine similarity plus optional category, color, and description overlap.
- Configurable minimum/possible/strong thresholds. Every result is a **potential match**, not proof of ownership.
- Match notifications to the verified reporters, with delivery status and failure details recorded in the database. Repeat match alerts are guarded by a database uniqueness constraint.
- Student-submitted private claims and a staff review workflow. A found item becomes **Returned only when a staff member approves a claim**.
- Student dashboard, match review, notification inbox, Django admin, and a separate staff dashboard with live database statistics.
- Responsive Bootstrap 5 interface with local styling, photo previews, accessible loading feedback, and helpful empty states.
- SQLite in development, Django migrations, upload validation/re-encoding, CSRF, permission checks, and automated tests.

## Project structure

```text
CampusFind-AI/
├── config/                 # Django settings and URL routing
├── portal/                 # Models, views, forms, matching, migrations, tests
├── templates/portal/       # Responsive Django pages
├── static/portal/          # App CSS, JavaScript, and favicon
├── media/                  # Sanitized uploaded report photos (local only)
├── .model-cache/           # Downloaded pretrained CLIP artifacts (local only)
├── manage.py
├── requirements.txt
└── .env                    # Local secrets/configuration; ignored by Git
```

## Architecture

```text
Browser (Bootstrap 5 / Django templates)
                │ CSRF-protected requests
                ▼
Django portal ─── Django ORM ─── SQLite (reports, claims, matches, notifications)
      │
      ├── Pillow: validate, orient, and re-encode uploaded photos
      ├── Transformers + CPU PyTorch: one cached CLIP model per app process
      ├── Matching service: stored normalized vectors → cosine similarity → ranked candidates
      └── Django email: SMTP when configured; console backend for local development
```

The model is loaded lazily on the first report with photos and reused in that Python process. Image vectors are stored with their model identifier; changing the configured CLIP model causes vectors to be regenerated when needed. A model/download/inference error is surfaced to the reporter, and **no fabricated fallback score is produced**.

## Requirements

- Windows, macOS, or Linux
- Python 3.13 (the setup below uses the Windows Python launcher)
- Internet access on the first report that triggers CLIP model download
- Enough disk space for the CPU PyTorch environment and the cached CLIP weights

The project is tested with Python 3.13, Django 5.2, CPU PyTorch, Transformers 4.x, Pillow, and SQLite. `requirements.txt` constrains the compatible major versions.

## Windows setup

Run commands from this project directory (`C:\smoke\CampusFind-AI`):

```powershell
py -3.13 --version
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Generate and set a private Django secret in `.env` (do not commit that file):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Copy the printed value into `DJANGO_SECRET_KEY` in `.env`. Set `COLLEGE_EMAIL_DOMAIN` to the exact domain confirmed by the college, for example `college.example.edu`; do not rely on an assumed college domain. When this setting is empty, the app accepts any syntactically valid email and still requires the recipient to verify it.

`EMAIL_HOST` left blank uses Django's console backend. Verification and password-reset links are printed in the terminal running Django. SMTP can be configured through `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, and `DEFAULT_FROM_EMAIL`.

Initialize the database and create a staff account:

```powershell
python manage.py migrate
python manage.py createsuperuser
```

Start the local app:

```powershell
python manage.py runserver 127.0.0.1:8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Student-facing pages are linked in the navigation. The staff dashboard is at `/staff/`; Django's built-in administration is at `/admin/`.

### AI image model

The default model is `openai/clip-vit-base-patch32`. It downloads on the first report submission and is cached under `.model-cache/` (change with `CAMPUSFIND_MODEL_CACHE`). The demo runs CPU inference; the first request can take several minutes. The model must be reachable and load successfully before real image scores can be generated.

Configurable matching and upload settings:

```dotenv
CLIP_MODEL_ID=openai/clip-vit-base-patch32
CAMPUSFIND_STRONG_THRESHOLD=0.82
CAMPUSFIND_POSSIBLE_THRESHOLD=0.62
CAMPUSFIND_MINIMUM_THRESHOLD=0.40
MAX_UPLOAD_SIZE_MB=5
```

All thresholds are cosine/combined-score cutoffs in the `0..1` range and must be ordered `minimum <= possible <= strong`. They are ranking settings, not accuracy guarantees. Candidate ranking uses the best cross-photo cosine score between the two reports, then adds bounded metadata signals: category, color, and lexical overlap in the name/description/brand.

If model files cannot be downloaded, the report and safe photo are still saved, the UI explains that matching is unavailable, and no AI match is written. Check the terminal log, internet access, model ID, disk space, and `.model-cache/`. On networks that inspect TLS, configure `REQUESTS_CA_BUNDLE` or `CURL_CA_BUNDLE` to the organization's approved CA certificate; do not disable certificate verification. A Windows Hugging Face symlink warning is informational; cache files still work without Developer Mode.

## Database and migrations

SQLite is stored in `db.sqlite3` and is ignored by Git. Models cover profiles, item reports, report images, image embeddings, potential matches, claim requests, and notifications.

```powershell
python manage.py makemigrations
python manage.py migrate
python manage.py showmigrations
```

Back up `db.sqlite3` and `media/` together before moving a demo instance. Do not delete either when updating code.

## Tests

Run the automated suite (auth, email verification, report submission, upload validation, search, mocked embedding/ranking, deduplicated notifications, claim approval/rejection, and authorization):

```powershell
python manage.py test portal.tests -v 2
```

The normal suite **mocks the embedding call for matching tests**; it does not pretend a mock is live AI. One opt-in test downloads/loads the real pretrained model and verifies a finite normalized embedding for a generated test image:

```powershell
$env:RUN_LIVE_IMAGE_TESTS = "true"
python manage.py test portal.tests.test_matching.LiveImageModelTests -v 2
Remove-Item Env:\RUN_LIVE_IMAGE_TESTS
```

This live inference test needs internet access and the model cache; leave it unset for fast, offline unit tests.

## Presentation demo

1. Register two student accounts, verify each using the local console email link, and sign in to each account in a separate browser/private window.
2. From one account, report a found item with a clear photo and campus location.
3. From the other, report the corresponding lost item with a different photo. The first real model load may take several minutes.
4. Open **AI matches** and compare the two photos, score, and reasons. Explain that similarity is a lead, not proof.
5. From the lost-item owner's account, submit private identifying details. Verify that the finder cannot view those details.
6. Sign in as the staff superuser, review the claim at `/staff/claims/`, and approve or reject it. Only approval marks both reports returned.
7. Show the staff dashboard's report/match/claim/return counts and notification email status.

## Security and privacy notes

- Never commit `.env`, `db.sqlite3`, uploaded `media/`, or `.model-cache/`.
- Set a strong `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, and explicit `DJANGO_ALLOWED_HOSTS` for any non-local deployment. Serve behind HTTPS and configure secure cookies, a production web server, static/media storage, backups, and SMTP.
- Configure the actual college email domain before inviting students. Verification tokens are single-use/expiring Django tokens.
- Public report pages show item details and photos only—not student email, USN, department, or private identifying notes. Private claim information is staff-only.
- Django's development server is for local demonstration, not production hosting. Production upload storage should be private or access-controlled according to college policy.
- AI ranking must never transfer ownership. Staff decision is required to mark a report returned.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `py -3.13` is not found | Install Python 3.13 and enable the Windows Python launcher, then recreate only this project's `.venv`. |
| `No module named django` | Activate this folder's environment and run `python -m pip install -r requirements.txt`. |
| Verification link is missing | With blank `EMAIL_HOST`, inspect the Django runserver terminal; with SMTP, check host, port, TLS, sender, and spam quarantine. |
| Email domain rejected | Set `COLLEGE_EMAIL_DOMAIN` to the college's confirmed domain in `.env`, then restart the server. |
| First report takes a long time | CLIP is downloading/loading. Keep the server running and check available disk/network access. |
| AI matching unavailable | Read the terminal's `portal.services` log; check model ID, network, permissions, and model cache. No fake scores are substituted. |
| Uploaded image rejected | Use a decodable JPG, PNG, or WebP no larger than the configured per-image size and image-dimension limits. |
| `no such table` | Run `python manage.py migrate` from the CampusFind AI directory. |
| Staff dashboard redirects away | Sign in with an account that has `is_staff=True` (the superuser created with `createsuperuser` qualifies). |
