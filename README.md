# Secure Bus Pass Validator

A Flask and OpenCV portfolio prototype for staff-assisted bus-pass validation. It supports authenticated administrators and route-assigned drivers, passholder management, eligibility checks, atomic fare processing in Indian rupees, duplicate protection, receipts, and an optional **one-to-one** face comparison for consenting passengers.

**Live portfolio demo:** [secure-buspass-demo.onrender.com](https://secure-buspass-demo.onrender.com/) — click Start demo to explore fictional passes and simulated fares.

[Installation](#local-setup-python-312) · [Registered portals](#registered-portals) · [API](#api-summary) · [Latest CI runs](https://github.com/sainithinburthi1-sketch/Facial-Recognization-for-Secure-Buspass-Validation/actions/workflows/ci.yml)

## Explore the app

| Role | What to try |
| --- | --- |
| Demo visitor | Select **DEMO-101** to check a prepaid pass. Confirm a simulated ride, then try again within 30 seconds to see duplicate protection. **DEMO-103** shows an expired pass. |
| Administrator | Search by part of a name or pass ID. Choose **Show all** to clear the filter. Use **Access** to issue passenger credentials. |
| Conductor | Check the route and pass, inspect physical proof, then confirm the ride. The receipt shows the transaction reference. |
| Passenger | Open a recent ride to see its receipt reference, how the fare was applied and what remained after the ride. |

### How a ride is processed

The browser sends a pass ID to Flask. The server checks eligibility against the staff account’s route. Once staff confirm the ride, a database transaction checks eligibility again, applies the fare rules and saves the receipt. The public sandbox uses isolated SQLite databases. The registered service can use PostgreSQL.

Enrollment is optional. Once enrolled, a valid motion check is required for each ride. Staff must select a pass and confirm consent before opening it. Hiding the tab stops the staff camera and clears unsaved samples. Enrollment rejects identical feature vectors and inconsistent samples. These checks cannot detect every replay or establish liveness. Automated tests check software behavior, not recognition accuracy.

## Try camera recognition on the public site

Start demo → select DEMO-101 → consent to using your own face → Start camera → Save face reference → Start motion check → Hold each pose for automatic capture. The page downloads about 8 MB of integrity-pinned [face-api 1.7.15](https://www.npmjs.com/package/@vladmandic/face-api) assets from this site. Camera frames and the reference stay in the tab. The first capture defines the reference for that fictional pass. Refreshing, switching passes, signing out, clearing data or a five-minute timeout removes it. The browser compares 128-value descriptors with an experimental Euclidean distance cutoff of 0.50. No real identity, accuracy or liveness is established. Local demo results cannot approve registered rides.

Run `python browser_models.py` to prepare local browser assets before deployment. The server can also provision them on first use. The private staff workflow below uses a separate OpenCV engine.

**Scope:** This is a research/demo application, not a certified identity, biometric, payment or public-transport system. Server-side staff face comparison is disabled by default. It does not prove liveness and does not authorize or charge a passenger automatically. An authorized operator must inspect the physical pass and accepted proof and explicitly confirm the ride; unenrolled passes retain the manual workflow.

## Local setup (Python 3.12)

```bash
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

Generate a fresh secret locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep it private: configure `BUSPASS_SECRET_KEY` in the environment, never commit it. For **localhost only**, set `BUSPASS_LOCAL_HTTP=1` to allow HTTP cookies. Production must use HTTPS and must NOT set this flag. For example in PowerShell:

```powershell
$env:BUSPASS_SECRET_KEY = (python -c "import secrets; print(secrets.token_urlsafe(48))")
$env:BUSPASS_LOCAL_HTTP = "1"
$env:BUSPASS_DEMO_MODE = "1"
```

For bash, use `export BUSPASS_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"; export BUSPASS_LOCAL_HTTP=1 BUSPASS_DEMO_MODE=1`.

Create staff accounts and seed **fictional** demo data:

```bash
python -m flask --app app create-user --username admin --role admin --route 'Route 101'
python -m flask --app app create-user --username driver --role driver --route 'Route 101'
python seed_data.py
python app.py
```

Enter strong, unique passwords at the prompts. Open http://127.0.0.1:5000 and sign in. No default passwords are included. On Windows PowerShell the commands above also work; quoting is supported. `python -m flask --app app disable-user USERNAME` revokes an account, including existing sessions.

Demo pass IDs: `DEMO-101` (prepaid rides), `DEMO-102` (unlimited monthly), `DEMO-103` (expired), `DEMO-104` (another route), `DEMO-105` (no balance). Demo mode uses a separate `instance/demo.sqlite3` database by default and never creates fake analytics or facial images. Seed refuses non-demo database names. For normal operation, unset demo mode and use a new `instance/buspass.sqlite3`; enroll real data only with appropriate governance and consent. Old `data/buspass.db` is deliberately not imported: it could contain synthetic or sensitive records.

## Registered portals

The public demo stays isolated. For the hosted service keep the existing demo settings and set these two private Render environment values, then redeploy.

- `BUSPASS_PORTAL_DATABASE_URL` holds the Neon PostgreSQL connection string including `sslmode=require`. Use a dedicated empty database. Never commit the connection string.
- `BUSPASS_ADMIN_PASSWORD` is a unique initial password of 12–256 characters. Sign in as `admin` and remove this environment value after setup. It only creates the first administrator in an empty staff database. Keep the existing random `BUSPASS_SECRET_KEY` stable and backed up securely. Separate session and template keys are derived from it. Losing it makes stored templates unusable.

The registered service initializes tables on startup. Set up a recovery plan and test restoring encrypted backups before collecting real passenger data. Verify the upstream model licenses and calibrate on private, consented samples before operational use.

1. At `/portal/admin/login`, sign in with an existing administrator account. The **Add new passenger** form opens automatically. Enter the name, pass type, route, expiry, balance or rides and status. Supply a unique pass ID or leave it blank to generate one, then select **Save pass**. Use **New passholder** to add another passenger. **Edit** renews or suspends a pass. **Access** issues or resets the passenger password. Provide credentials privately.
2. For optional enrollment, select **Enroll**, obtain explicit consent, start the camera and select **Start enrollment check**. Hold each requested pose steady for automatic capture within 20 seconds. After all six poses pass, inspect physical proof and select **Save template** within 45 seconds. The server processes the frames in memory and stores the encrypted template. **Revoke template** removes it. Verified OpenCV models download at startup. If models are unavailable, enrolled rides are blocked. Arrange assisted verification for passengers unable to use a camera.
3. Under **Account access**, choose **Conductor** and assign a username, route and password. Conductors use the same staff sign-in and receive a restricted dashboard. Check the pass ID, obtain consent and compare with the webcam. Inspect physical proof before confirming a ride. Comparison alone never deducts a fare. The experimental cosine threshold defaults to 0.50 and can be set with `BUSPASS_PORTAL_THRESHOLD`. A face match alone is insufficient.
4. At `/portal/passenger`, sign in with pass ID and password for the digital pass, balance, remaining rides, expiry, enrollment status and last 50 completed rides. Resetting the password signs out previous sessions.

Standalone private deployments use `/admin/login`, `/login` and `/passenger` without the hosted prefix.

[Local webcam and spoof trials, plus PostgreSQL migration instructions](LOCAL_TESTS.md)

## Workflow

1. Admin creates a unique pass with type, assigned route, expiry, balance and optional prepaid rides. Admin can edit, delete and revoke face templates. Driver cannot manage passenger records.
2. Staff enters the presented pass ID and checks eligibility; the assigned route comes from the authenticated server-side account, not a request parameter.
3. For an enrolled pass, confirm consent, start the camera and select **Start motion check**. Inspect physical proof independently.
4. Staff checks the confirmation box and submits a ride. Within one database transaction, the application verifies status, expiry, route, duplicate protection, available rides or balance, applies the debit, and inserts a receipt. Repeated UUID requests replay the original receipt, not another charge. Successful validation begins the 30-second cooldown. The default fare is ₹2.50 (250 paise); set `BUSPASS_FARE_PAISE` for the intended currency policy. `Unlimited Monthly` is unlimited; `Monthly Commuter` is explicitly prepaid/paid, not unlimited.
5. Driver sees their own receipts and stats; admin sees all. Analytics reflect actual transactions rather than fabricated scores.

## Active motion check for enrolled passes

1. Ask the passenger to face the camera in good light. Read each prompt aloud from the passenger’s perspective. For a turn, keep the eyes level. For a tilt, look forward and bring one ear toward the shoulder.
2. Hold each pose until it is captured automatically within 20 seconds. The browser checks consecutive frames locally and sends only the selected frame for each pose to the server. Stop the camera or hide the tab to cancel. The server requests a frontal pose, four shuffled movements, then another frontal pose. It matches every capture to the enrolled template and checks nose displacement along the eye axis and head roll. A mismatch, duplicate feature vector or timeout requires a new check.
3. Inspect accepted physical proof and confirm within 45 seconds. The approval is single-use and tied to the staff session, route, pass and encrypted template. Receipt retries using the same request ID do not debit again.

**Deployment** — Keep one Gunicorn worker with threads as in the Render configuration. Challenge state is in process memory. Restarts invalidate outstanding checks. Multiple workers would require shared atomic state or sticky routing. Reload any already-open dashboard after deployment.

**Photo and screen screening** — The hosted portal additionally runs [anti-spoof-mn3](https://docs.openvino.ai/2023.3/omz_models_model_anti_spoof_mn3.html) on each enrollment and challenge face crop. The original ONNX model is downloaded from Open Model Zoo and checked against a pinned digest. The experimental cutoff requires a real-face score above 0.50. Test under relevant lighting and camera conditions before operational use. The browser-only sandbox uses motion prompts without this server classifier.

**Limits** — This is an experimental motion challenge using a normal camera. It has no depth sensor or trusted capture path. A prepared video, injected camera feed, moving print or generated face might pass. Motion thresholds require field testing with consenting volunteers. Never treat a failed check as proof of fraud. Arrange an accessible, supervised alternative for passengers who cannot perform these movements. A passenger can withdraw consent and have an administrator revoke the template.

## Optional face enrollment (experimental)

The administrator starts a separate randomized check for each new enrollment or replacement. Each capture must show the requested pose and match every earlier face in that check. Temporary feature vectors are encrypted in worker memory. Reset, failure or expiry clears the candidate. Only a one-use enrollment approval can save the template derived from those captures. The API rejects batch uploads and ride approvals. A failed replacement leaves the existing template in place. Existing enrollments are unchanged and were not retroactively checked. Verify identity independently because a live face alone does not prove ownership of a pass.


The old LBPH gallery, synthetic training data and heuristic anti-spoof claims have been removed. The optional engine uses OpenCV YuNet detection, SFace feature embeddings and cosine similarity. It rejects zero/multiple faces, insufficient image size, blur and poor exposure. Enrolling six verified poses creates one encrypted normalized embedding, rather than storing raw images or retraining a global identity model. Images are transient; never enable proxy request-body logging. The model is versioned by its file hashes, and changing a model requires re-enrollment.

Provision appropriate trusted and license-compatible ONNX model files separately. **The models are not bundled**. Review the [YuNet license](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/LICENSE) and [SFace license](https://github.com/opencv/opencv_zoo/blob/main/models/face_recognition_sface/LICENSE), including suitability for your use, then run:

```bash
python setup_face_models.py --download
```

This downloads anti-spoof-mn3 from Open Model Zoo and the exact YuNet 2023mar and SFace 2021dec releases from [official OpenCV Zoo weights](https://huggingface.co/opencv/opencv_zoo), verifies their SHA-256 digests against pinned values, and tests inference on blank numerical arrays. Run without `--download` to verify manually provisioned weights in `private_models/`. This verifies compatibility, **not recognition accuracy**. No photos are needed or downloaded. Set these environment variables together after calibrating:

| Variable | Purpose |
|---|---|
| `BUSPASS_FACE_DETECTOR` | Local path to compatible YuNet ONNX model |
| `BUSPASS_FACE_RECOGNIZER` | Local path to compatible SFace ONNX model |
| `BUSPASS_FACE_KEY` | Private Fernet key; generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `BUSPASS_FACE_THRESHOLD` | Cosine threshold calibrated using representative consented samples; no default is assumed |

For standalone deployments, also set `BUSPASS_FACE_PRESENTATION` to the verified `private_models/anti-spoof-mn3.onnx` file to enable presentation screening. The hosted portal loads all three models together. A blank or partial core configuration intentionally disables face endpoints. Invalid complete model configuration fails at startup. The key must be stored separately from the database and backed up securely. A lost/rotated key requires revoking old templates and enrolling again. A comparison score is **not a probability**; use it only as advisory evidence. The motion challenge has no independently measured attack detection or field accuracy metrics. Never rely on it to deny access or assert fraud. Always offer a manual proof alternative.

### Evaluate before enabling

Create a private CSV with `split,left,right,same,left_subject,right_subject` columns; `split` must be `validation` or `test`, `same` is `1` for same identity and `0` otherwise. Paths are relative to the manifest. Use pseudonymous subject identifiers. The evaluator rejects duplicate pairs, identical captures, inconsistent labels and subject/image leakage between splits. Use only freely consenting people, with different people across validation/test and separate captures within pairs. Include genuine and non-match pairs, varied lighting, poses, devices, demographics and accessibility needs. Keep the manifest and photos outside the repo. Run:

```bash
python evaluate_faces.py private/pairs.csv --detector private_models/face_detection_yunet_2023mar.onnx --recognizer private_models/face_recognition_sface_2021dec.onnx --target-fmr 0.01
```

The evaluator selects an empirical threshold **on validation only**, reports false match / non-match rates on the untouched test split, and reports quality-rejected pairs. These are conditional-on-quality metrics (not guarantees); evaluate sample sizes, confidence intervals, acquisition failure, demographics, latency, and separate spoof/replay datasets before any real deployment. No real-data accuracy has been measured by this repository.

## Production-style packaging

```bash
python -m pytest -q
node --check static/js/app.js
node --check static/js/webcam.js
# With configured secret + persistent database and HTTPS reverse proxy:
gunicorn --bind 127.0.0.1:8000 --workers 1 --threads 4 'app:create_app()'
```

`Dockerfile` contains a non-root Gunicorn container and health check. Build with `docker build -t buspass .`; provide a private environment file containing the secret and settings and mount a persistent writable volume at `/var/lib/buspass`. Run behind an HTTPS reverse proxy; do not expose the container's port directly to the public network. Use `docker run --rm -it --env-file /secure/path/buspass.env -v buspass-data:/var/lib/buspass buspass python -m flask --app app create-user ...` to create accounts interactively. Provision optional model files as read-only volumes at configured paths. `/healthz` reports database connectivity without revealing passenger information.

SQLite WAL plus a single write transaction is suitable for a single-host portfolio demo. Private staff deployments can now select PostgreSQL with BUSPASS_DB. A multi-bus deployment still needs per-device credentials, monitored queues, backups, load testing, reliability planning, and validated security/privacy controls. An optional public sandbox deployment is described below. It is not an operational multi-bus deployment.

## Deploy a public portfolio sandbox on Render

The included [Render Blueprint](render.yaml) runs the actual Flask/Gunicorn application on a free web service without a separate database or permanent disk. Only fictional demo passes are available. Visitors select **Start demo** instead of signing in; each gets a separate 30-minute sandbox with driver permissions, five fictional records, simulated fares and their own receipts. Staff login, passholder editing and server biometric enrollment are unavailable. Optional public comparisons run only in the browser. The public sandbox is single-worker, rate-limited, and capped at 100 sessions; inactive/expired sandbox files are removed on later demo starts. Free hosting can sleep or restart, clearing temporary demo data. Never deploy operational records with this blueprint.

1. Sign into [Render](https://dashboard.render.com/), choose **New → Blueprint** and connect this repository.
2. Select the main branch and review the free service described by `render.yaml`. Render generates the session secret; no password or biometric key is needed.
3. Deploy and open the actual URL assigned by Render, then verify `/healthz` and the Start demo flow. Do not assume a URL before Render assigns it. See [Render Blueprint docs](https://render.com/docs/infrastructure-as-code).

For a local version of the public sandbox only, additionally set `BUSPASS_PUBLIC_DEMO=1` and `BUSPASS_DEMO_MODE=1`, with a fresh demo.sqlite3 path in an isolated directory, then run `python app.py`. Do not set the public flag for private staff or webcam experiments.

## Browser and model smoke tests

```bash
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python -m pytest -q tests/browser_smoke.py
python setup_face_models.py --download
```

CI separates backend unit tests, real Chromium interaction tests, and OpenCV model compatibility checks. The browser tests use temporary fictional databases. No real face accuracy, camera hardware or PAD validation is inferred from these tests.

## API summary

All `/api/` endpoints require staff sessions. POST/PUT/DELETE require a CSRF token. Admin-only: GET/POST `/api/passholders`, PUT/DELETE `/api/passholders/<id>`, POST `/api/enroll_face/start`, `/api/enroll_face/capture`, `/api/enroll_face/cancel` and `/api/enroll_face`, DELETE `/api/face/<pass_id>`, GET `/api/audit`. Both roles: POST `/api/check`, POST `/api/validate`, POST `/api/face/start`, POST `/api/face/compare`, GET `/api/stats`, GET `/api/logs`. The former continuous `/api/validate_frame` and training endpoint are intentionally removed. Public `/login` and `/healthz` do not expose passenger records.

### Find passholders

Administrators can send a JSON body such as `{"query":"DEMO"}` to `POST /api/passholders/search?offset=0` with their session and `X-CSRF-Token`. The search treats wildcard characters literally. Each page returns up to 100 records in `data`. If `has_more` is true, increase the offset by 100. The search term stays out of the URL.

## Source layout

- `app.py`: app factory, auth, roles, validation, APIs and secure response headers
- `portals.py`: passenger sessions, receipts and account management
- `database.py`, `postgres.py`: SQLite and PostgreSQL data access, transactional ride receipts and audit log
- `face_engine.py`: optional face embeddings, image quality gates and encrypted templates
- `evaluate_faces.py`: offline evaluation and threshold calibration
- `seed_data.py`: fictional records, separate demo database
- `templates/`, `static/`: staff dashboards, camera preview and explicit confirmation
- `tests/`, `.github/workflows/ci.yml`: regression tests and CI
- `Dockerfile`, `requirements*.txt`: reproducible installation and deployment template

## Privacy and known limitations

See [SECURITY.md](SECURITY.md). No raw face images, runtime database, model binaries or keys belong in GitHub; earlier Git commits may still contain the original synthetic demo data and historical artifacts. Do not add real passenger data. The repository owner should review and remove any sensitive historical material if present. This upgrade intentionally does not rewrite shared Git history or remove local data.

MIT license; see [LICENSE](LICENSE).
