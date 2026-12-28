# Private webcam trials on Windows

Use Python 3.12 with Tcl/Tk installed, a webcam and an ordinary local terminal. Open PowerShell in the repository. No Flask login, server, image dataset or hosting credentials are needed.

```powershell
git pull --ff-only origin main
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe setup_face_models.py --download
.\.venv\Scripts\python.exe camera_lab.py --threshold 0.5
```

The example threshold 0.5 is an arbitrary lab setting for trying the interface. It does not configure the staff application. See the model licenses in the README before downloading. Once weights are installed, trials work offline. Use `--camera 1` if your second camera is preferred. If multiple programs use the webcam, close them first.

1. Explain the experiment and confirm voluntary participation, including any use of photographs and recordings. Keep other people outside the frame. Use only material the participant authorized for these trials.
2. With the reference participant facing the camera, click **Capture enrollment sample** three times, changing pose slightly between frames. This creates a session-only encrypted reference. A failed enrollment clears the samples.
3. Select **Genuine**. Capture a centered face, then follow the randomly selected direction in the mirrored preview and click **Capture turned face** within eight seconds. Repeat in different lighting and at different distances.
4. With the reference unchanged, select **Different person** and repeat with a second consenting volunteer. For **Printed photo**, **Screen photo** and **Video replay**, present authorized material of the reference participant to the camera. Use the correct label before each attempt. Skip any category without appropriate material.
5. Choose **Show aggregate results**. The terminal prints accepted counts, failures, timeouts, sample size and acceptance fraction for each category. Empty categories have no score. The genuine failure fraction is one minus its acceptance fraction. A different-person or attack acceptance is an error. Include quality failures and timeouts when reporting these end-to-end results.
6. **Discard reference and enroll again** clears the active reference and keeps session totals. **Close and clear session** ends capture. The program does not write photos, embeddings or results to disk. Aggregate output remains in terminal history.

The pose rule checks relative nose motion across two captures. It can fail on a genuine participant and accept a replay. Testing a few presentations cannot establish liveness or population accuracy. The experiment is isolated from fare decisions. Keep a manual alternative available. For threshold evaluation, collect a separate consented validation set and test with different participants as described in the README. Keep a fixed threshold during the held-out trial. Record device, lighting, number of participants and failures alongside the aggregate report.

# Private staff database

The public demo and local demo use separate temporary or local SQLite files. PostgreSQL is available for private staff deployments by setting `BUSPASS_DB` to a PostgreSQL URL in a secret manager and unsetting both demo flags. Use a dedicated empty schema with a trusted search path. Configure verified TLS for network connections. A fresh database initializes on app startup.

For an existing staff SQLite database created by this version of the project, back up the database and encryption key separately. Stop all writers. Set `BUSPASS_SQLITE_SOURCE` to the source file path and `BUSPASS_POSTGRES_TARGET` to the connection URL of the empty destination. Run `python migrate_postgres.py` from the repository root. The copy checks SQLite integrity, locks destination tables, copies records in a transaction, resets ID sequences and verifies counts. It refuses a populated destination. It does not convert the legacy LBPH database.

Check the reported counts, staff login, receipts and template availability before switching BUSPASS_DB. Keep the original model files and encryption key for encrypted records. Roll back to the untouched SQLite backup before accepting any new writes if verification fails. After new writes, reconcile changes before rolling back. No production migration runs automatically.
