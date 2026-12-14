# Nepal ForestWatch

A Streamlit dashboard for monitoring NASA FIRMS VIIRS 375 m near-real-time active
fire detections within Nepal. It supports date, confidence and satellite filters,
an interactive location map, time-series and administrative summaries, and CSV
export. It contains no fabricated fire observations.

## Project structure

```text
Nepal-FireWatch/
├── app.py
├── forestwatch/
│   ├── __init__.py
│   ├── analytics.py
│   ├── data.py
│   ├── operations.py
│   ├── processing.py
│   └── visualizations.py
├── tests/
│   ├── test_app.py
│   ├── test_data.py
│   ├── test_operations.py
│   └── test_processing.py
├── scripts/
│   └── deployment_smoke.py
├── .env                    # Local NASA key; ignored by git
├── .env.example
├── data/cache/             # Created as needed; excluded from version control
├── .streamlit/config.toml
├── requirements.txt
└── README.md
```

## Local setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

Put your key in the project-root `.env` file:

```dotenv
FIRMS_MAP_KEY=YOUR_NASA_FIRMS_MAP_KEY
```

The app loads `.env` automatically at startup. `.env` is excluded from git;
keep your real key private. The key stays server-side and is not placed in a
dashboard input. You can also configure it as an environment variable.

If PowerShell script activation is restricted, run commands directly with
`.venv\Scripts\python.exe -m pip install -r requirements.txt` and
`.venv\Scripts\python.exe -m streamlit run app.py`.

Request a free NASA FIRMS MAP_KEY at
<https://firms.modaps.eosdis.nasa.gov/api/area/>. Do not commit credentials.
Streamlit deployment can use `FIRMS_MAP_KEY` as an environment variable or a
secret named `FIRMS_MAP_KEY`; the app reads it server-side.

## Run tests

```powershell
python -m pytest -q
```

The app tests cover startup without a configured key, API retries, batch limits,
and process-local rate limiting. For a live local or deployed health check, run:

```powershell
python scripts/deployment_smoke.py http://localhost:8501
python scripts/deployment_smoke.py https://YOUR-APP.streamlit.app
```

## Deployment

Deploy to Streamlit Community Cloud by selecting this repository, setting
`app.py` as the entry point, and adding `FIRMS_MAP_KEY` under app secrets.
Install dependencies from `requirements.txt`. The app requests current
administrative boundaries from geoBoundaries and FIRMS observations from NASA;
deployment therefore requires outbound HTTPS access. If a live request fails,
the app uses a previously downloaded local cache, labels its timestamp and
reports the live-request error. Cache files are local and excluded from git.

The app also enforces a 60-second per-session cooldown and a process-wide limit
of 12 fetch starts per 10 minutes, and emits credential-free success/failure
metrics to the hosting logs. The process-wide limit resets on restart and is
not shared between multiple app instances; use a shared store and edge-level
rate limiting before scaling beyond one instance. The health script verifies
that Streamlit serves its health endpoint; it does not validate NASA credentials
or substitute for an end-to-end live data check.

## Data pipeline and interpretation

1. Request up to 30 recent days for the selected VIIRS feed from NASA FIRMS,
   using consecutive batches of at most 5 days and a Nepal-encompassing bounding box.
2. Load Nepal ADM0 and ADM1 open GeoJSON from geoBoundaries; use local cached
   copies if a boundary request fails.
3. Normalize columns, parse dates and numeric fields, remove invalid coordinates,
   missing essential fields and exact duplicates.
4. Spatially intersect detections with Nepal, then associate ADM1 names by
   point-in-polygon.
5. Apply dashboard filters and compute temporal and regional counts.

A 30-day request makes six FIRMS API calls. The returned point data is typically
manageable for Pandas and GeoPandas; the map can become visually busy during
high-activity periods, so use date, confidence, and satellite filters to narrow
the view. NASA's per-request limit is 5 days, not the dashboard's overall window.

Confidence categories `h`/`high` and numeric values >=80 are treated as high.
The map uses distinct marker colors for high and other confidence observations.

**Scientific limitations:** VIIRS active-fire pixels are thermal-anomaly
detections, not confirmed wildfires, fire perimeters, burned area, or damage
measurements. Clouds, satellite overpass timing, sensor resolution, false
alarms, geolocation and near-real-time processing can affect results. An
absence of detections is not evidence that no fire occurred. Administrative
statistics depend on the boundary dataset vintage and spatial assignment.
Always consult NASA FIRMS source metadata and independently validate findings
before operational or scientific decisions.

## Sources

- NASA Fire Information for Resource Management System (FIRMS), VIIRS 375 m
  near-real-time: <https://firms.modaps.eosdis.nasa.gov/>
- geoBoundaries open administrative boundaries:
  <https://www.geoboundaries.org/>
