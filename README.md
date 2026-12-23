# WattLedger AI — Smart Building Energy Intelligence

**Intelligent Energy Prediction and Equipment-Level Fault Monitoring Using Data Engineering and Machine Learning**

A local, CPU-compatible web application based on `New Features - VenkatMounika.docx`. It uses **FastAPI, SQLite, Jinja2, HTML/CSS/JavaScript, Pandas, Scikit-learn and XGBoost**. No GPU, cloud account, paid AI key, WAMP/MySQL server or external chart CDN is required. The database starts empty except for the administrator account; actual datasets are imported through the application. The UI is responsive and includes interactive SVG charts, not a static design.

## 1. Requirements

- Windows 10/11, 64-bit Python **3.10** (recommended); Python 3.11 or 3.12 can also be used with compatible wheels.
- 8 GB RAM recommended; 4 GB may be sufficient for the smaller UCI dataset. About 2–5 GB free storage for virtual environment and data.
- Internet for the initial dependency install and dataset downloads. After data and dependencies are available, the application runs locally/offline.
- A modern Edge or Chrome browser. No hardware meter is necessary for historical data replay.

## 2. Windows setup — easiest method

1. Extract `WattLedger_AI_Complete_Project.zip` into a normal writable local folder (e.g. `C:\Projects\WattLedger_AI`). Do not run directly from the ZIP preview. Do not move the `.venv` folder after installation.
2. Install 64-bit Python 3.10 if not installed. Select **Add Python to PATH** during installation. In Command Prompt, verify with `py -3.10 --version` or `python --version`.
3. Open the extracted `WattLedger_AI` directory. Double-click `SETUP_WINDOWS.bat`. It creates `.venv`, installs dependencies, checks dependencies, initializes the database and creates the Admin account. Review any error before continuing.
4. Double-click `START_WINDOWS.bat`. Leave the console open while using the website.
5. In a browser, visit **http://127.0.0.1:8000**.
6. Sign in with the initial administrator credentials:
   - Username: `admin`
   - Password: `admin`
7. Change this default password immediately in **Account settings** (click the administrator name in the sidebar). New passwords must be at least 8 characters. This is a local educational application; do not expose it to the internet with default credentials.

## 3. Windows Command Prompt setup — one command at a time

Open CMD (not PowerShell). Adjust the folder path to your actual extracted location.

```bat
cd /d "C:\Projects\WattLedger_AI"
py -3.10 --version
py -3.10 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip check
python -c "import app; print('Database ready')"
python run.py
```

If `py` is not recognized, first check `python --version` and use `python -m venv .venv` instead of the `py -3.10` command (only if the detected version is Python 3.10–3.12). Do not use `python -3.10`; that is an argument for the Windows Python launcher, not the interpreter.

To start again later, run `START_WINDOWS.bat`, or `cd /d` into the project folder and run `.venv\Scripts\python.exe run.py`. Stop the server with Ctrl+C. If port 8000 is occupied:

```bat
set WATT_PORT=8001
.venv\Scripts\python.exe run.py
```

Open http://127.0.0.1:8001 instead. The application binds to localhost by default.

## 4. Admin workflow — datasets, training and model comparison

1. Login as Admin.
2. Open **Data engineering** in the sidebar.
3. Click **Download & import dataset** on **UCI Appliances Energy Prediction**. This is the recommended first dataset. The button downloads the archive, validates and normalizes readings, creates the source building and metered assets, and records the import in SQLite. The download requires internet. If it fails, expand **Offline import from downloaded ZIP**, download from the direct link in your browser and upload the unchanged ZIP.
4. Optional: also download **UCI Household Electric Power Consumption**. It imports the latest 365 days (not the full 47-month history) to limit CPU/storage usage. The source archive is approximately 20 MB. Do not rename data columns inside the ZIP.
5. Open **Equipment**. Choose the `Appliances (aggregate)` asset for the first forecast. Inspect the reading preview. The dataset timestamps reflect historical measurement dates, not the current day.
6. Open **Model lab**, select the same asset, and click **Train XGBoost, Random Forest & Linear Regression**. Models require at least 240 usable hourly samples after the 168-hour lag warmup. The UCI appliance series is intended to meet this requirement. Training runs in a CPU thread; keep the page open. Model artifacts are saved in `data/models/`.
7. Examine validation MAE, test MAE, RMSE and R². The model with lowest validation MAE is selected and refitted for deployment. Training is performed separately for each asset; select another asset and train again if desired. The chart shows actual versus predicted test values.
8. Open **Energy forecast**, select the trained asset, choose Next hour, Next 24 hours or Next 7 days and click **Generate forecast**. It predicts from the end of the recorded series, not necessarily from today's date. Export forecast CSV if desired.
9. Open **Fault monitor**, select a metered source such as `Lighting meter`. Click **Assess latest reading** or **Replay next hour**. Continuous replay automatically checks stored readings in sequence every ~2 seconds plus processing time; stop it to refresh the dashboard. At least 48 earlier hourly readings are needed. A fault is not guaranteed on every reading, and no anomalies are fabricated.
10. Open **Investigations** to see automatically created abnormal events. Choose Open / Investigating / Closed, record operator inspection and maintenance notes, and save. Closed investigations require notes.
11. Open **Notifications** to see automatic in-app alerts (read/unread is tracked per account). No external email/SMS service is configured. Mark notifications as read.
12. Open **Threshold settings** to adjust Low, Medium and High statistical deviation thresholds. Defaults: 2, 3 and 5; they must increase in that order.
13. Open **Operators** to view, enable or disable operator accounts. Open **Reports** to export investigations (CSV/PDF), energy readings and forecasts, and view recent audit records.

## 5. Operator workflow

1. Sign out of Admin. On the login page click **Create account**. Enter a real name, unique username and password of 8 or more characters.
2. Sign in with the new Operator account. Operators have access to the shared monitoring workspace, but cannot download public datasets, train models, change severity thresholds, register equipment or manage users.
3. Select the required meter or equipment in **Equipment**, **Energy forecast** or **Fault monitor**.
4. For a source already trained by Admin, generate hourly/daily/weekly predictions. Forecast totals are stored with the user ID and timestamp.
5. For registered custom equipment, upload actual measurements as CSV in Equipment, or submit a new hourly reading under Fault monitor. Manual live entry saves the reading and automatically assesses it when enough past observations exist.
6. Use historical replay to process saved readings. Review the expected range, actual value, robust deviation score, Isolation Forest and residual Bollinger flags, severity, and potential causes.
7. Review the **Investigations** and **Notifications** pages. Inspect the equipment safely, document the cause if confirmed, update maintenance status, and export reports. Do not interpret statistical flags as confirmed mechanical faults.

## 6. Dataset details and download sources

| Dataset | Purpose | Notes |
|---|---|---|
| UCI Appliances Energy Prediction, DOI 10.24432/C5VC8G | Forecasting, aggregate appliance and lighting meter monitoring | 19,735 original ten-minute observations; Wh converted to hourly kWh, six samples required for a complete hour. Outdoor temperature averaged per hour; occupancy absent. |
| UCI Individual Household Electric Power Consumption, DOI 10.24432/C58K54 | Whole-house and circuit group monitoring | Minute-level global active power kW converted to hourly kWh by dividing the sum by 60. Sub-metering Wh divided by 1000; 60 valid samples required. Latest 365 days imported. Missing measurements are not treated as zero. |
| LBNL Fault Detection and Diagnostics | Optional research reference for equipment-level sensor data | External link provided; not automatically imported and no supervised fault classifier is trained. Map appropriate equipment energy sensor values to the custom CSV schema before importing. |

Official UCI data pages:
- https://archive.ics.uci.edu/dataset/374/appliances-energy-prediction
- https://archive.ics.uci.edu/dataset/235/individual-household-electric-power-consumption

Direct ZIP archives used by the buttons:
- https://archive.ics.uci.edu/static/public/374/appliances+energy+prediction.zip
- https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip

Optional LBNL source: https://faultdetection.lbl.gov/data/

Original dataset creators and licenses are described on the source pages. No public dataset archive is redistributed in this project. All test fixtures are generated only inside a temporary directory by the tests, never preloaded in the user database.

### Custom equipment CSV format

Admin must first create a building/equipment via **Equipment → Register metered equipment** (e.g. your actual building and air conditioner). Select that newly registered equipment and upload CSV. The CSV header template is downloadable from the UI; fill it using your actual meter readings. Required fields: `timestamp`, `energy_kwh`; optional: `temperature`, `occupancy`. Each row is one hourly interval's energy (not instantaneous kW). Timestamp must be on the hour, such as `2026-12-01 08:00:00`. Use a consistent time basis, preferably local meter time without timezone; consistent timezone-aware CSVs are normalized to UTC. Negative/invalid energy values and duplicate times in an upload are removed. Existing stored timestamps are not overwritten. Non-hourly data must be aggregated externally first. Do not import unrelated equipment into the same asset. Use at least 18 days of continuous measurements for forecasting and 48 prior readings for anomaly detection.

Public household circuits are explicitly labeled as circuit groups. Their anomaly flags cannot identify which physical appliance failed. For real equipment-level detection, import actual individually metered equipment histories. Labelled fault data, extra sensors and expert review are required to validate diagnostic accuracy or root causes.

## 7. Algorithms and architecture

```text
UCI archives / actual equipment CSV / manual hourly reading
                |
                v
Data engineering: unit conversion, filtering, deduplication, hourly normalization
                |
                v
SQLite database (users, buildings, assets, readings, models, forecasts, events,
                 notifications, datasets, settings, audit)
                |
       +--------+--------+
       |                 |
Forecasting         Fault assessment
XGBoost             Past-only same-hour median / MAD
Random Forest       Residual Bollinger Band + Isolation Forest
Linear Regression   Configurable severity thresholds
       |                 |
       +--------+--------+
                v
Admin / Operator dashboard -> recommendations, alerts, investigations, reports
```

- **Regression feature engineering:** cyclic hour/day-of-week, lagged energy (1/2/24/48/168 hours), previous 24-hour rolling mean, previous temperature and occupancy where available. Optional missing feature values are filled with zero inside the model pipeline; absence is not presented as an observed occupancy/temperature. Targets and required lag values must exist; missing energy targets are not imputed.
- **Chronological split:** 80% development and 20% final holdout. Last 20% of the development period is used to select a model by MAE. Test results are one-step-ahead with observed earlier readings; they are not a 168-hour recursive forecast accuracy guarantee. Deploy the selected model refitted on all usable history. MAE and RMSE are in kWh; R² can be negative. No classification accuracy is claimed for regression.
- **Multi-step predictions:** autoregressive recursive forecast for 1, 24 or 168 hours, using model-predicted energy for future lags. Latest observed temperature/occupancy are held constant; no weather API or occupancy sensor is assumed. Long-horizon errors can accumulate. A gap in a required recent lag returns a clear error instead of fabricating history.
- **Fault monitoring:** past-only historical median, preferably matching hour of day, and robust standardization using median absolute deviation (MAD), with a small scale floor. Normal / Low / Medium / High are determined by absolute robust z-score. A causal residual Bollinger band and Isolation Forest offer additional statistical evidence, not independent validated mechanical fault diagnosis. Event timestamp is excluded from the baseline. Replays cannot duplicate the same assessment/alert.
- **Energy-saving recommendation:** observed peak average hour, measured unoccupied intervals when occupancy is supplied, anomaly direction and operational review guidance. No guaranteed cost saving or confirmed root-cause label is claimed.
- **Notifications:** automatically stored in-app when an abnormal assessment occurs. Continuous replay runs only while the monitoring page is open. The local app is not a connected IoT service; a hardware feed, scheduled background service, email/SMS provider and production deployment hardening would require additional integration.

## 8. Project folder structure

```text
WattLedger_AI/
  app.py                FastAPI routes, auth, monitoring and exports
  engine.py             ML forecasting and anomaly detection
  datasets.py           Download and dataset preprocessing
  storage.py            SQLite schema, password hashing and storage
  run.py                Local server launcher
  RESET_ADMIN.py        Interactive admin password reset
  requirements.txt      Python dependencies
  SETUP_WINDOWS.bat     Environment creation and DB initialization
  START_WINDOWS.bat     Local server startup
  TEST_WINDOWS.bat      Isolated software tests
  templates/            Jinja2 HTML pages
  static/               Custom CSS and interactive SVG chart JavaScript
  data/                 Initially empty; runtime SQLite, session key and models
  tests/                Isolated integration tests
  README.md             This guide
  TEST_RESULTS.txt      Test environment and scope
```

## 9. Test and troubleshooting

Run `TEST_WINDOWS.bat` or `.venv\Scripts\python.exe -m unittest discover -s tests -v`. Tests use an isolated temporary directory and test-only generated fixtures; they do not modify the actual workspace database. They check authentication, permissions, dataset conversion, custom import, training, all three horizons, alerts, replay, investigation closure, exports and pages. They do not guarantee real-world energy forecasting accuracy or physical fault detection accuracy.

- **Missing libraries:** run `.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.venv\Scripts\python.exe -m pip check`.
- **Wrong Python:** install 64-bit Python 3.10 and recreate `.venv` if the environment was created by a different interpreter. Use the Windows launcher (`py -3.10`), not `python -3.10`.
- **XGBoost DLL load error:** install Microsoft Visual C++ Redistributable 2015–2022 x64 from Microsoft's official site and use 64-bit Python.
- **Download/network error:** open the UCI source or ZIP link in your browser, save the archive, then use offline ZIP import. Do not disable TLS verification. Firewall or source outages can still prevent downloads.
- **Not enough history / forecast gaps:** select a more complete meter, or provide continuous hourly readings; do not fill arbitrary missing measurements with zeros.
- **No anomaly:** that reading may be normal or have too little history. Check the robust thresholds and source type. Do not lower thresholds simply to force an alert.
- **Forgot admin password:** stop the server, then run `.venv\Scripts\python.exe RESET_ADMIN.py` in CMD. Enter a new password of at least eight characters.
- **Backup:** stop the server before copying the entire `data` directory (contains database, session secret and trained models). Store it securely. Never load untrusted `.joblib` artifacts. For a clean local installation, stop the server and rename the existing `data` folder to a backup folder before restarting. This creates a fresh database with default credentials; it does not preserve active records.

## 10. Scope and verification

All eight requested enhancements are implemented as a local software monitoring workflow. Statistical anomaly severity is not a supervised mechanical-fault classifier; the UCI datasets do not provide ground-truth mechanical failure labels. Equipment-level monitoring uses individually metered custom equipment when supplied. LBNL is linked as optional research data, not a trained labelled fault detector. Actual equipment telemetry, background unattended streaming, external notifications and multi-tenant authorization are not included; this is a single shared workspace for Admin and Operators. FastAPI was chosen instead of Flask because it was available for local integration testing. Tests were run in a Linux Python environment, not on Windows; dependency installation and internet archive downloading need to be performed on the user's machine. See `TEST_RESULTS.txt` for specifics.
