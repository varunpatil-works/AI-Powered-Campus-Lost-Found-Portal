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
├── Dockerfile               # Container image for Render and Oracle
├── compose.yaml              # Oracle VM app + Caddy HTTPS proxy
├── render.yaml               # Render Free UI/demo Blueprint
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

`EMAIL_HOST` left blank uses Django's console backend unless `BREVO_API_KEY` is set, in which case the Brevo HTTPS email backend is selected. Set `DEFAULT_FROM_EMAIL` to a sender address verified in Brevo. SMTP can still be configured through `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, and `EMAIL_USE_TLS` for hosts that permit SMTP. Never commit API keys.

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

## Oracle Cloud Always Free deployment (demo)

The repository includes an ARM64-compatible Docker deployment for an Oracle Linux/Ubuntu VM. The Compose stack runs Django behind Caddy with automatic HTTPS and stores SQLite, uploaded photos, and the CLIP cache in a persistent Docker volume on the VM. Use **demo/test data only** until college privacy requirements are reviewed and private image access is implemented.

Oracle's free plan is **not a hosting SLA**: account creation normally requires phone and card verification (Oracle says the card is not charged unless the account is upgraded), A1 capacity can be unavailable, and Oracle can reclaim idle Always Free instances. You must personally create the cloud account and VM; never send cloud credentials or SSH private keys in chat. Check that the selected VM and every resource show **Always Free eligible** before provisioning. Set a budget/usage alerts and do not upgrade the account or select paid resources if you need to remain at $0.

1. Create/sign into Oracle Cloud Free Tier, select your home region carefully, and provision an **Always Free eligible** Ampere A1 Ubuntu VM (ARM64; within the current free OCPU/RAM/block-volume allowance). Assign a reserved public IP. Set the NSG/security-list ingress rules for TCP 80/443 from the internet; restrict SSH TCP 22 to your own IP.
2. Install Docker Engine and its Compose plugin from Docker's official Ubuntu instructions. Attach via SSH and install Git if it is not present.
3. Point a DNS name you control to the reserved public IP (an A record). Caddy needs that hostname to issue HTTPS. Do not expose the site by plain HTTP for sign-in or report creation.
4. Clone this public repository onto the VM and enter its folder:

   ```bash
   git clone https://github.com/varunpatil-works/AI-Powered-Campus-Lost-Found-Portal.git
   cd AI-Powered-Campus-Lost-Found-Portal
   cp .env.example .env
   ```

5. Edit `.env` **on the VM only**. Generate a secret with `python3 -c 'import secrets; print(secrets.token_urlsafe(48))'`, put it in `DJANGO_SECRET_KEY`, then configure:

   ```dotenv
   DJANGO_DEBUG=false
   DJANGO_ALLOWED_HOSTS=your.domain.example
   CSRF_TRUSTED_ORIGINS=https://your.domain.example
   DJANGO_SECURE_SSL=true
   CAMPUSFIND_DOMAIN=your.domain.example
   ```

   Set `COLLEGE_EMAIL_DOMAIN` only to a domain approved by MVJCE. Configure SMTP if delivery outside the VM console is required. Never add `.env` to Git.
6. Deploy with:

   ```bash
   docker compose up -d --build
   docker compose ps
   docker compose logs -f campusfind
   ```

7. Open `https://your.domain.example/health/` and confirm `{"status":"ok"}`. Create a staff account on the VM with `docker compose exec campusfind python manage.py createsuperuser`. Confirm the account/records are demo-only.
8. For updates, `git pull` and `docker compose up -d --build`. Back up the `campusfind_data` Docker volume and keep the backup off the VM. **Do not** run `docker compose down -v`; it deletes persistent app data. A VM boot-volume snapshot alone may not include a separate Docker volume depending on how the VM is configured.

The free deployment uses a persistent SQLite file and local image storage on the VM; it is a single-instance demonstration, not a production availability design. VM loss, deletion, account suspension, provider reclamation, or storage exhaustion can still cause outages/data loss. Keep tested backups. The app's current report photos are public media URLs, so do not upload photos or reports containing real student IDs, contact details, or sensitive identifiers. Before any real campus launch, implement access-controlled media delivery, review privacy/retention with the college, test disaster recovery and email delivery, and use an operational hosting plan with a clear availability/support policy.

The deployment uses HTTPS-only cookies, HTTPS redirects, and one-year HSTS, but deliberately does **not** force HSTS onto every subdomain or set the irreversible browser preload flag. Django's `check --deploy` reports those two as advisories; enable them only after confirming every affected subdomain is HTTPS-only and you have intentionally chosen preload.

## Render Free deployment (UI/demo only)

The repository also includes `render.yaml` for a one-click **Render Free demo**. Render Free has 512 MB RAM, while the pretrained CLIP model weights alone are about 605 MB. This Blueprint therefore sets `CAMPUSFIND_MATCHING_ENABLED=false`; it does not load CLIP, generate embeddings, or create visual match scores. Lost/found reporting, browse/search, authentication, and staff flows remain available as a **temporary demo**, not a full AI deployment.

1. Sign in to Render and choose **New → Blueprint**.
2. Select the public `varunpatil-works/AI-Powered-Campus-Lost-Found-Portal` repository and its `main` branch.
3. Review `render.yaml`; create `campusfind-ai-demo` on the **Free** plan and allow Render to generate `DJANGO_SECRET_KEY`.
4. Wait for the deploy to become live, then open its `onrender.com` URL and `/health/`.
5. In the Render service's environment settings, add `BREVO_API_KEY` using a Brevo API key and set `DEFAULT_FROM_EMAIL` to a sender verified in Brevo. Keep `EMAIL_HOST` unset so the app selects the Brevo HTTPS backend. Render Free blocks outbound SMTP on ports 25/465/587; this API integration uses HTTPS instead. Without `BREVO_API_KEY`, verification emails are printed in the service logs and are not delivered to inboxes.
6. To authenticate the sender domain and improve delivery, use a domain you control and complete the DNS authentication records shown in Brevo. A free Gmail sender can be verified but is not recommended for production delivery.

The service sleeps after 15 minutes without traffic; waking can take about a minute. Its filesystem is ephemeral, so **all demo accounts, reports, SQLite data, uploaded photos, and local cache can disappear on a restart, sleep, or deploy**. The first AI model download is deliberately not attempted. Never enter real student data or identity-card photos. These limits are imposed by the free service; keep the Oracle instructions above for the full CLIP version.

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
